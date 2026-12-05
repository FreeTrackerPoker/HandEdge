"""
HandEdge — application de bureau : une fenêtre native (Qt WebEngine) qui affiche l'interface web du tracker,
avec le serveur local intégré (rien à lancer à côté, pas de navigateur).

Lancement : ./venv/bin/python tracker_app.py   (ou double-clic sur Tracker.app, créé par make_tracker_app.sh)
Raccourcis : Cmd+R recharger, Cmd+plus / Cmd+moins / Cmd+0 zoom (Ctrl sous Windows ; F5 recharge aussi).
"""
import os
import sys
import threading
import time

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

import diag
import paths
import tracker_server

APP_PORT = 8777      # port fixe : les filtres mémorisés (localStorage) sont liés à l'adresse
DATA_DIR = paths.DATA_DIR


def make_icon(size=512):
    """Icône : carré arrondi bleu et courbe montante blanche (la même que dans la page)."""
    pm = QtGui.QPixmap(size, size)
    pm.fill(QtCore.Qt.GlobalColor.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    m = size * 0.1                                   # marge façon icônes macOS
    r = QtCore.QRectF(m, m, size - 2 * m, size - 2 * m)
    grad = QtGui.QLinearGradient(r.topLeft(), r.bottomRight())
    grad.setColorAt(0, QtGui.QColor("#6f9bff"))
    grad.setColorAt(1, QtGui.QColor("#3d6ef0"))
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(r, r.width() * 0.225, r.width() * 0.225)
    pen = QtGui.QPen(QtGui.QColor("white"), r.width() * 0.085)
    pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    pts = [(7, 22), (13, 15), (18, 19), (25, 10)]   # coordonnées du favicon (viewBox 32)
    path = QtGui.QPainterPath()
    for i, (x, y) in enumerate(pts):
        pt = QtCore.QPointF(r.left() + (x - 2) / 28 * r.width(), r.top() + (y - 2) / 28 * r.height())
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    p.drawPath(path)
    p.end()
    return pm


class FolderPicker(QtCore.QObject):
    """Sélecteur de dossier du système pour le bouton « Choisir un dossier… » de la page.
    La page appelle GET /api/pick-folder ; le serveur (son propre thread) appelle picker(), qui fait ouvrir la
    fenêtre par le thread de l'interface et attend le choix. Marche pareil sur Mac et Windows."""
    requested = QtCore.Signal(object)

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.busy = threading.Lock()                     # une seule fenêtre de sélection à la fois
        self.requested.connect(self._pick, QtCore.Qt.ConnectionType.QueuedConnection)

    def _pick(self, box):
        t0 = time.time()
        try:
            w = self.window
            if w.isMinimized():
                w.showNormal()
            w.raise_()
            w.activateWindow()
            start = os.path.expanduser("~/Desktop")
            dlg = QtWidgets.QFileDialog(w, "Dossier d'historiques de mains", start)
            dlg.setFileMode(QtWidgets.QFileDialog.FileMode.Directory)
            dlg.setOption(QtWidgets.QFileDialog.Option.ShowDirsOnly, True)
            dlg.setWindowModality(QtCore.Qt.WindowModality.ApplicationModal)
            # Windows refuse souvent le premier plan à une fenêtre qui ne suit pas directement un clic dans l'appli :
            # on la remonte explicitement une fois affichée (sinon elle peut s'ouvrir derrière le Tracker)
            QtCore.QTimer.singleShot(0, lambda: (dlg.raise_(), dlg.activateWindow()))
            QtCore.QTimer.singleShot(300, lambda: (dlg.raise_(), dlg.activateWindow()))
            diag.event("Sélecteur de dossier : ouverture")
            ok = dlg.exec()
            files = dlg.selectedFiles() if ok else []
            box["path"] = files[0] if files else ""
            diag.event(f"Sélecteur de dossier : fermé après {time.time() - t0:.0f} s, "
                       + (f"dossier choisi ({diag.short(box['path'])})" if box["path"] else f"sans choix (code {ok})"))
        except Exception as e:
            diag.event(f"Sélecteur de dossier : erreur {type(e).__name__}: {e}")
            raise
        finally:
            box["done"].set()

    def __call__(self):
        """Chemin choisi, "" si annulé, None si une fenêtre de sélection est déjà ouverte."""
        if not self.busy.acquire(blocking=False):
            diag.event("Sélecteur de dossier : déjà ouvert, nouvelle demande ignorée")
            return None
        try:
            box = {"path": "", "done": threading.Event()}
            diag.event("Sélecteur de dossier : demande reçue de la page")
            self.requested.emit(box)
            box["done"].wait()
            return os.path.normpath(box["path"]) if box["path"] else ""
        finally:
            self.busy.release()


class Clipboard(QtCore.QObject):
    """Presse-papiers du système pour la page (bouton « Diagnostic ») : appelé par le serveur (son thread),
    exécuté par le thread de l'interface. Plus fiable que l'API web du presse-papiers dans Qt WebEngine."""
    requested = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.requested.connect(lambda t: QtWidgets.QApplication.clipboard().setText(t), QtCore.Qt.ConnectionType.QueuedConnection)

    def __call__(self, text):
        self.requested.emit(text)


class Page(QWebEnginePage):
    """Page web du tracker. Les liens vers l'extérieur (téléchargement d'une mise à jour, GitHub…) s'ouvrent dans le
    navigateur du système, pas dans la fenêtre du Tracker."""

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if url.scheme() in ("http", "https") and url.host() not in ("localhost", "127.0.0.1"):
            QtGui.QDesktopServices.openUrl(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)


class Window(QtWidgets.QMainWindow):
    def __init__(self, url):
        super().__init__()
        self.setWindowTitle("HandEdge")
        self.settings = QtCore.QSettings("HandEdge", "HandEdge")
        os.makedirs(DATA_DIR, exist_ok=True)
        # profil persistant (filtres mémorisés) ; rattaché à l'application pour être détruit après la page
        self.profile = QWebEngineProfile("tracker", QtWidgets.QApplication.instance())
        self.profile.setPersistentStoragePath(os.path.join(DATA_DIR, "web"))
        self.profile.setCachePath(os.path.join(DATA_DIR, "cache"))
        self.profile.downloadRequested.connect(self.on_download)               # export CSV
        self.view = QWebEngineView(self)
        self.view.setPage(Page(self.profile, self.view))
        # le moteur d'affichage (processus à part) peut planter, ex. pilote graphique : on le note et on recharge
        self.view.page().renderProcessTerminated.connect(self.on_render_crash)
        self.view.page().setBackgroundColor(QtGui.QColor("#0d0f14"))   # pas de flash blanc au démarrage
        self.view.setZoomFactor(float(self.settings.value("zoom", 1.0)))
        self.setCentralWidget(self.view)
        self.view.load(QtCore.QUrl(url))

        for keys, fn in ((QtGui.QKeySequence.StandardKey.Refresh, self.view.reload),     # Cmd+R (Mac), F5 (Windows)
                         (QtGui.QKeySequence("Ctrl+R"), self.view.reload),              # Ctrl = Cmd sur Mac
                         (QtGui.QKeySequence.StandardKey.ZoomIn, lambda: self.zoom(+0.1)),
                         (QtGui.QKeySequence("Ctrl+="), lambda: self.zoom(+0.1)),
                         (QtGui.QKeySequence.StandardKey.ZoomOut, lambda: self.zoom(-0.1)),
                         (QtGui.QKeySequence("Ctrl+0"), lambda: self.zoom(0))):
            a = QtGui.QAction(self)
            a.setShortcut(keys)
            a.triggered.connect(fn)
            self.addAction(a)

        geo = self.settings.value("geometry")
        if geo is None or not self.restoreGeometry(geo):
            screen = QtGui.QGuiApplication.primaryScreen().availableGeometry()
            self.resize(min(1480, screen.width() - 80), min(980, screen.height() - 60))

    def on_download(self, req):
        """Téléchargement demandé par la page (export CSV) : on demande où l'enregistrer."""
        default = os.path.join(os.path.expanduser("~/Downloads"), req.downloadFileName())
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Enregistrer l'export", default, "CSV (*.csv)")
        if not path:
            req.cancel()
            return
        req.setDownloadDirectory(os.path.dirname(path))
        req.setDownloadFileName(os.path.basename(path))
        req.accept()

    def zoom(self, step):
        z = 1.0 if step == 0 else min(2.0, max(0.5, self.view.zoomFactor() + step))
        self.view.setZoomFactor(z)
        self.settings.setValue("zoom", z)

    def on_render_crash(self, status, code):
        diag.event(f"Le moteur d'affichage s'est arrêté ({status}, code {code}) : rechargement de la page")
        QtCore.QTimer.singleShot(1000, self.view.reload)

    def closeEvent(self, e):
        diag.event("Fenêtre fermée par l'utilisateur")
        self.settings.setValue("geometry", self.saveGeometry())
        super().closeEvent(e)


def _qt_messages(mode, context, message):
    """Messages internes de Qt (avertissements, erreurs du moteur web) -> journal, sans le bruit connu."""
    if "Skia Graphite" in message:
        return
    kind = {QtCore.QtMsgType.QtWarningMsg: "avertissement", QtCore.QtMsgType.QtCriticalMsg: "ERREUR",
            QtCore.QtMsgType.QtFatalMsg: "ERREUR FATALE"}.get(mode)
    if kind:
        print(f"Qt {kind} : {message}", file=sys.stderr)


RUNNING_FLAG = os.path.join(DATA_DIR, "en_cours.flag")    # présent pendant que l'appli tourne ; effacé à la fermeture


def _graphics_mode():
    """Affichage sans accélération graphique (rendu logiciel), plus stable avec certains pilotes :
    - Windows : toujours par défaut (le moteur web y faisait planter l'appli ou la fenêtre de sélection de dossier) ;
      réglage "safe_graphics": false dans tracker_settings.json pour réactiver l'accélération ;
    - Mac / Linux : accélération gardée (choix de l'utilisateur, 2026-12-05 : le rendu logiciel ralentit l'affichage).
      Si la session précédente ne s'est pas fermée normalement (plantage, mais aussi batterie vide), seulement la
      session suivante est sans accélération, sans l'enregistrer. Le réglage "safe_graphics" est ignoré ici (une
      ancienne version l'enregistrait pour toujours après un arrêt anormal).
    Variable TRACKER_SAFE_GRAPHICS=1 pour forcer le mode sans accélération partout."""
    settings = tracker_server.load_settings()
    safe = os.environ.get("TRACKER_SAFE_GRAPHICS") == "1"
    if sys.platform == "win32":
        if "safe_graphics" not in settings:
            settings["safe_graphics"] = True             # pas de 3D dans le Tracker : aucune différence visible
            tracker_server.save_settings(settings)
        if os.path.exists(RUNNING_FLAG) and not settings.get("safe_graphics"):
            diag.event("La session précédente ne s'est pas fermée normalement : passage en affichage sans accélération graphique")
            settings["safe_graphics"] = True
            tracker_server.save_settings(settings)
        safe = safe or bool(settings.get("safe_graphics"))
    else:
        if "safe_graphics" in settings:                  # réglé automatiquement par une ancienne version
            del settings["safe_graphics"]
            tracker_server.save_settings(settings)
            diag.event("Accélération graphique réactivée (réglage automatique d'une ancienne version retiré)")
        if os.path.exists(RUNNING_FLAG):
            diag.event("La session précédente ne s'est pas fermée normalement : cette session est sans accélération graphique")
            safe = True
    if safe:
        flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (flags + " --disable-gpu --disable-gpu-compositing").strip()
        os.environ.setdefault("QT_OPENGL", "software")
        diag.event("Affichage sans accélération graphique (mode sûr)")
    with open(RUNNING_FLAG, "w") as fl:
        fl.write(str(os.getpid()))


def _other_instance():
    """Un Tracker répond déjà sur son port fixe ? (fenêtre ouverte, ou processus resté en arrière-plan)"""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/edition.js", timeout=1.5) as r:
            return b"TrackerEdition" in r.read()
    except Exception:
        return False


def main():
    diag.install()
    diag.event(f"Démarrage de HandEdge (processus {os.getpid()}, {sys.platform})")
    if _other_instance():
        diag.event("HandEdge est déjà ouvert : arrêt de ce lancement")
        _app = QtWidgets.QApplication(sys.argv)
        QtWidgets.QMessageBox.information(None, "HandEdge", "HandEdge est déjà ouvert.\n\nSi tu ne vois pas sa fenêtre, il est "
                                          "peut-être resté bloqué en arrière-plan : ferme « HandEdge » dans le Gestionnaire "
                                          "des tâches (Ctrl+Maj+Échap) ou le Moniteur d'activité, puis relance-le.")
        return
    _graphics_mode()
    QtCore.qInstallMessageHandler(_qt_messages)
    QtWidgets.QApplication.setApplicationName("HandEdge")
    QtWidgets.QApplication.setApplicationDisplayName("HandEdge")
    app = QtWidgets.QApplication(sys.argv)
    app.setWindowIcon(QtGui.QIcon(make_icon()))
    clipboard = Clipboard()                              # déclaré avant le serveur : la page le voit dès son chargement
    tracker_server.COPY_TEXT = clipboard
    server, url, _ = tracker_server.start(port=APP_PORT)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    w = Window(url)
    picker = FolderPicker(w)
    tracker_server.PICK_FOLDER = picker
    w.show()
    diag.event(f"Fenêtre ouverte ({url})")
    code = app.exec()
    diag.event(f"Fin de l'application (code {code})")
    try:
        os.remove(RUNNING_FLAG)                          # fermeture normale : pas de mode sûr au prochain lancement
    except OSError:
        pass
    server.shutdown()
    sys.exit(code)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--write-icon":     # utilisé par make_tracker_app.sh
        _app = QtWidgets.QApplication([])
        make_icon(256 if sys.argv[2].lower().endswith(".ico") else 1024).save(sys.argv[2])   # .ico : 256 px max
    else:
        main()
