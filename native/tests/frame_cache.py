from pathlib import Path
import tempfile
from PyQt6.QtCore import QUrl,QTimer,QMetaObject
from PyQt6.QtGui import QGuiApplication,QImage
from PyQt6.QtQuick import QQuickView
app=QGuiApplication([])
with tempfile.TemporaryDirectory() as folder:
 root=Path(folder);target=root/'frame.png';qml=root/'main.qml'
 qml.write_text('''import QtQuick
import PlasmaPaper.Scene 1.0 as Native
Rectangle {
 id: root
 width: 3440; height: 1440; color: "#267bbd"
 function capture() {
  root.grabToImage(function(result) { Native.FrameCache.save(result,"'''+target.as_uri()+'''"); }, Qt.size(3440,1440));
 }
}''')
 view=QQuickView();view.setSource(QUrl.fromLocalFile(str(qml)));view.show()
 QTimer.singleShot(50,lambda:QMetaObject.invokeMethod(view.rootObject(),'capture'))
 timer=QTimer();timer.timeout.connect(lambda:app.quit() if target.exists() else None);timer.start(50)
 QTimer.singleShot(5000,lambda:app.exit(1))
 result=app.exec();image=QImage(str(target));assert result==0 and image.width()==3440 and image.height()==1440
 assert image.pixelColor(100,100).name()=='#267bbd'
 print('Full-resolution atomic cache write passed: 3440 × 1440')
 view.close()
