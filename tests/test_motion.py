import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import json
import math
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image,ImageChops,ImageStat
from PyQt6.QtCore import Qt,QPoint,QEasingCurve
from PyQt6.QtGui import QImage,QPainter
from PyQt6.QtWidgets import QApplication,QWidget
from PyQt6.QtTest import QTest
from plasmapaper.motion import StatusIndicator,StatusButton,AnimatedMenu


class MotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.parent=QWidget()
        self.owner=SimpleNamespace(tokens={'text':'#00ffc8','primary_text':'#00ffc8'})

    def tearDown(self):
        self.parent.close()
        self.parent.deleteLater()
        self.app.processEvents()

    def test_completion_finishes_the_original_full_turn_before_morphing(self):
        glyph=StatusIndicator(self.owner,self.parent)
        with patch('plasmapaper.motion.motion_enabled',return_value=True),patch('plasmapaper.motion.time.monotonic',return_value=10):
            glyph.set_status('saving')
        with patch('plasmapaper.motion.time.monotonic',return_value=10.062):
            glyph.set_status('saved')
        self.assertAlmostEqual(glyph.start_phase,.1)
        self.assertAlmostEqual(glyph.finish_duration,.744)
        with patch('plasmapaper.motion.time.monotonic',return_value=10.062+.4):
            glyph.tick()
        self.assertEqual(glyph.morph,0)
        with patch('plasmapaper.motion.time.monotonic',return_value=10.062+.744+.16):
            glyph.tick()
        self.assertAlmostEqual(glyph.phase,.3)
        self.assertAlmostEqual(glyph.morph,.875)
        glyph.timer.stop()

    @staticmethod
    def composite(image):
        image=image.convertToFormat(QImage.Format.Format_RGBA8888)
        rgba=Image.frombytes('RGBA',(image.width(),image.height()),image.bits().asstring(image.sizeInBytes()))
        result=Image.new('RGBA',rgba.size,'#131313')
        result.alpha_composite(rgba)
        return result.convert('RGB')

    def test_rendered_transition_matches_original_svg_frames(self):
        frames=json.loads((Path(__file__).parent/'fixtures/cardly-saving-frames.json').read_text())
        glyph=StatusIndicator(self.owner,self.parent)
        for frame in frames:
            circle,path=frame['circle'],frame['path']
            angle=float(frame['rotation'].removeprefix('rotate(').removesuffix('deg)'))
            attrs=lambda values:' '.join(k+'="'+v+'"' for k,v in values.items())
            svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 20 20"><g transform="rotate({angle} 10 10)"><circle {attrs(circle)}/></g><path {attrs(path)}/></svg>'
            expected=self.composite(QImage.fromData(svg.encode()))
            glyph.status='saved'
            glyph.phase=angle/360
            glyph.morph=-float(circle['stroke-dashoffset'])/(2*math.pi*6.7*.72)
            image=QImage(144,144,QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
            painter=QPainter(image)
            painter.scale(8,8)
            glyph.render(painter,flags=QWidget.RenderFlag.DrawChildren)
            painter.end()
            actual=self.composite(image)
            error=sum(ImageStat.Stat(ImageChops.difference(expected,actual)).mean)/3
            self.assertLess(error,1.1,f'Morph {glyph.morph:.3f}')

    def test_button_label_and_glyph_animate_in_and_out_together(self):
        button=StatusButton('Apply',self.owner)
        button.setParent(self.parent)
        button.resize(130,36)
        self.parent.show()
        self.app.processEvents()
        with patch('plasmapaper.motion.motion_enabled',return_value=True):
            button.set_status('saving')
            self.assertEqual(button.layout_progress,0)
            self.assertEqual(button.glyph_opacity.opacity(),0)
            QTest.qWait(85)
            self.assertGreater(button.layout_progress,0)
            self.assertLess(button.layout_progress,1)
            self.assertAlmostEqual(button.glyph_opacity.opacity(),button.layout_progress)
            QTest.qWait(150)
            self.assertEqual(button.layout_progress,1)
            button.set_status('idle')
            self.assertEqual(button.layout_progress,1)
            QTest.qWait(85)
            self.assertGreater(button.layout_progress,0)
            self.assertLess(button.layout_progress,1)
            QTest.qWait(150)
            self.assertEqual(button.layout_progress,0)
            self.assertFalse(button.indicator.isVisible())

    def test_menu_fades_out_cubic_without_moving_or_resizing(self):
        menu=AnimatedMenu(self.parent)
        menu.addAction('Rename profile…')
        menu.addAction('Duplicate profile…')
        with patch('plasmapaper.motion.motion_enabled',return_value=True):
            menu.popup(QPoint(80,80))
            geometry=menu.geometry()
            self.assertEqual(menu.open_animation.easingCurve().type(),QEasingCurve.Type.OutCubic)
            QTest.qWait(40)
            self.assertGreater(menu.opacity_effect.opacity(),0)
            self.assertLess(menu.opacity_effect.opacity(),1)
            self.assertEqual(menu.geometry(),geometry)
            QTest.qWait(110)
            self.assertEqual(menu.opacity_effect.opacity(),1)
            self.assertEqual(menu.geometry(),geometry)
        menu.close()

    def test_disabled_motion_is_immediate(self):
        button=StatusButton('Apply',self.owner)
        button.setParent(self.parent)
        with patch('plasmapaper.motion.motion_enabled',return_value=False):
            button.set_status('saving')
            self.assertEqual(button.layout_progress,1)
            self.assertFalse(button.indicator.timer.isActive())
            button.set_status('saved')
            self.assertEqual(button.indicator.morph,1)
            button.set_status('idle')
            self.assertEqual(button.layout_progress,0)
