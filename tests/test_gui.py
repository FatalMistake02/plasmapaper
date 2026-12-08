import copy
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from PIL import Image
from PyQt6.QtCore import Qt, QPoint
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication
from plasmapaper.core import Store, default_spec
from plasmapaper.gui import Window


class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.image=self.root/'wallpaper.png'
        Image.new('RGB',(300,200),'#2255aa').save(self.image)
        self.live=[{'connector':'DP-1','fingerprint':'a','model':'Ultrawide','pixels':[3440,1440],'geometry':[1080,200,3440,1440]},
                   {'connector':'HDMI-1','fingerprint':'b','model':'Portrait','pixels':[1080,1920],'geometry':[0,0,1080,1920]}]
        self.entries=[{'monitor':m,'spec':default_spec(self.image)} for m in self.live]
        self.store=Store(self.root/'store')
        state=self.store.load()
        state['profiles']=[{'id':'a','name':'Evening','activity':'test','entries':self.entries},
                           {'id':'b','name':'Morning','activity':'test','entries':copy.deepcopy(self.entries)}]
        self.store.save(state)
        self.patches=[patch('plasmapaper.gui.plasma.monitors',return_value=self.live),
                      patch('plasmapaper.gui.plasma.snapshot',return_value={'activity':'test','entries':[]}),
                      patch('plasmapaper.gui.plasma.current_profile',return_value=copy.deepcopy(self.entries)),
                      patch('plasmapaper.gui.sync_desktop')]
        for p in self.patches:p.start()
        self.window=Window(self.store)
        self.window.show()
        self.wait(lambda:len(self.window.display_map.thumbs)==2)

    def wait(self,fn):
        until=time.monotonic()+5
        while not fn() and time.monotonic()<until:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(fn())

    def tearDown(self):
        self.window.dirty=False
        self.wait(lambda:not self.window.busy and not self.window.preview_worker)
        self.window.close()
        self.app.processEvents()
        for p in self.patches:p.stop()
        self.temp.cleanup()

    def test_saved_profile_refresh_does_not_wait_for_desktop_renderer(self):
        self.window.profiles.setCurrentRow(0)
        with patch('plasmapaper.gui.plasma.snapshot',side_effect=RuntimeError('Plasma did not respond within 15 seconds.')) as native:
            self.window.refresh(initial=True)
        native.assert_not_called()
        self.assertEqual(self.window.profile_id,'a')
        self.assertTrue(self.window.apply_button.isEnabled())
        self.assertFalse(self.window.status_row.isVisible())

    def test_external_apply_updates_open_window(self):
        self.window.profiles.setCurrentRow(0)
        state=self.store.load();state['active']='a';self.store.save(state)
        self.window.state=copy.deepcopy(state)
        state['active']='b';self.store.save(state)
        self.wait(lambda:self.window.profile_id=='b')
        self.assertEqual(self.window.state['active'],'b')
        self.assertFalse(self.window.dirty)

    def test_external_apply_preserves_draft_and_save_uses_latest_state(self):
        self.window.profiles.setCurrentRow(0)
        self.window.offset_x.setValue(75)
        history=copy.deepcopy(self.window.undo_stack)
        state=self.store.load();state['active']='b'
        state['profiles'][1]['name']='Changed elsewhere'
        self.store.save(state)
        self.window.sync_external_state()
        self.assertTrue(self.window.dirty)
        self.assertEqual(self.window.specs[0]['x'],75)
        self.assertEqual(self.window.undo_stack,history)
        self.window.save_only();self.wait(lambda:not self.window.busy)
        latest=self.store.load()
        self.assertEqual(latest['active'],'b')
        self.assertEqual(latest['profiles'][1]['name'],'Changed elsewhere')
        self.assertEqual(latest['profiles'][0]['entries'][0]['spec']['x'],75)
        self.assertFalse(self.window.dirty)

    def test_apply_accepts_external_revision_before_watcher_fires(self):
        self.window.profiles.setCurrentRow(0)
        state=self.store.load();state['active']='b';self.store.save(state)
        with patch('plasmapaper.plasma.write_native',return_value=[{'connector':'DP-1'},{'connector':'HDMI-1'}]):
            self.window.apply_current();self.wait(lambda:not self.window.busy)
        self.assertEqual(self.store.load()['active'],'a')
        self.assertFalse(self.window.status_row.isVisible())

    def test_profile_cards_load_from_disk_without_regeneration(self):
        self.wait(lambda:'a' in self.window.profile_thumbs and not self.window.preview_worker)
        card=self.window.profile_thumbs['a'].toImage().copy()
        self.window.preview_timer.stop()
        self.window.quitting=True
        self.window.close()
        with patch('plasmapaper.gui.profile_previews.thumbnail',wraps=__import__('plasmapaper.profile_previews',fromlist=['thumbnail']).thumbnail) as render:
            self.window=Window(self.store)
            self.assertEqual(self.window.profile_thumbs['a'].toImage().pixelColor(128,72),card.pixelColor(128,72))
            self.window.show()
            self.wait(lambda:not self.window.preview_worker and not self.window.preview_timer.isActive())
            render.assert_not_called()

    def test_profile_card_changes_only_after_save_not_edit_or_apply(self):
        self.window.profiles.setCurrentRow(0)
        self.wait(lambda:'a' in self.window.profile_thumbs and not self.window.preview_worker)
        card=self.window.profile_thumbs['a'].toImage().copy()
        key=self.window.profile_thumbs['a'].cacheKey()
        red=self.root/'red.png'
        Image.new('RGB',(300,200),'red').save(red)
        with patch('plasmapaper.gui.QFileDialog.getOpenFileName',return_value=(str(red),'')):
            self.window.choose_image()
        self.wait(lambda:not self.window.preview_worker and not self.window.preview_timer.isActive())
        self.assertEqual(self.window.profile_thumbs['a'].cacheKey(),key)
        self.assertEqual(self.window.profile_thumbs['a'].toImage(),card)
        with patch('plasmapaper.plasma.write_native',return_value=[]):
            self.window.apply_current()
            self.wait(lambda:not self.window.busy)
        self.window.make_previews()
        self.wait(lambda:not self.window.preview_worker)
        self.assertEqual(self.window.profile_thumbs['a'].cacheKey(),key)
        self.assertEqual(self.window.profile_thumbs['a'].toImage(),card)
        self.assertTrue(self.window.dirty)
        self.window.save_only()
        self.wait(lambda:not self.window.busy)
        self.wait(lambda:not self.window.preview_worker and not self.window.preview_timer.isActive())
        self.assertNotEqual(self.window.profile_thumbs['a'].toImage(),card)
        self.assertEqual(self.window.profile_thumbs['a'].toImage().pixelColor(128,72).name(),'#ff0000')

    def test_apply_draft_preserves_saved_profile_and_undo_until_explicit_save(self):
        state=self.store.load()
        state['active']='a'
        self.store.save(state)
        self.window.state=copy.deepcopy(state)
        self.window.profiles.setCurrentRow(0)
        original_profiles=copy.deepcopy(state['profiles'])
        self.window.offset_x.setValue(45)
        specs=copy.deepcopy(self.window.specs)
        history=copy.deepcopy(self.window.undo_stack)
        with patch('plasmapaper.plasma.write_native',return_value=[{'connector':'DP-1'},{'connector':'HDMI-1'}]) as native,patch.object(self.store,'import_image',wraps=self.store.import_image) as imported,patch.object(self.window,'ask_name') as name:
            self.window.apply_current()
            self.wait(lambda:not self.window.busy)
            native.assert_called_once()
            imported.assert_not_called()
            name.assert_not_called()
        persisted=self.store.load()
        self.assertEqual(persisted['profiles'],original_profiles)
        self.assertIsNone(persisted['active'])
        self.assertTrue(self.window.dirty)
        self.assertTrue(self.window.save_button.isVisible())
        self.assertEqual(self.window.specs,specs)
        self.assertEqual(self.window.undo_stack,history)
        with patch('plasmapaper.plasma.write_native') as native:
            self.window.save_only()
            self.wait(lambda:not self.window.busy)
            native.assert_not_called()
        saved=next(p for p in self.store.load()['profiles'] if p['id']=='a')
        self.assertEqual(saved['entries'][0]['spec']['x'],45)
        self.assertFalse(self.window.dirty)

    def test_apply_current_desktop_never_prompts_for_name_or_creates_profile(self):
        self.window.offset_y.setValue(25)
        before=self.store.path.read_bytes()
        with patch('plasmapaper.plasma.write_native',return_value=[]),patch.object(self.window,'ask_name') as name,patch.object(self.store,'import_image') as imported:
            self.window.apply_current()
            self.wait(lambda:not self.window.busy)
            name.assert_not_called()
            imported.assert_not_called()
        self.assertEqual(self.store.path.read_bytes(),before)
        self.assertIsNone(self.window.profile_id)
        self.assertTrue(self.window.dirty)
        self.assertTrue(self.window.undo_stack)

    def test_save_and_apply_keep_workspace_stable_and_block_edits_while_writing(self):
        import threading
        self.window.profiles.setCurrentRow(0)
        for applying in (False,True):
            self.window.offset_x.setValue(self.window.offset_x.value()+20)
            self.wait(lambda:not self.window.preview_worker and not self.window.preview_timer.isActive())
            QTest.qWait(180)
            self.window.display_map.setFocus()
            self.app.processEvents()
            before=self.window.inspector_content.grab().toImage()
            artwork={i:p.cacheKey() for i,p in self.window.display_map.thumbs.items()}
            selected=self.window.selected_connector
            item=self.window.profiles.item(0)
            gate=threading.Event()
            import_image=self.store.import_image
            def slow_import(path):
                gate.wait(3)
                return import_image(path)
            def apply(store,profile,live):
                gate.wait(3)
                return [],[]
            with patch.object(self.store,'import_image',side_effect=slow_import),patch.object(self.window,'load_profile',wraps=self.window.load_profile) as reload,patch('plasmapaper.gui.plasma.apply_wallpapers',side_effect=apply):
                try:
                    self.window.save(applying)
                    self.assertTrue(self.window.busy)
                    self.assertTrue(self.window.centralWidget().isEnabled())
                    self.assertTrue(self.window.offset_x.isEnabled())
                    offset=self.window.offset_x.value()
                    QTest.keyClick(self.window.offset_x,Qt.Key.Key_Up)
                    pos=self.window.profiles.visualItemRect(self.window.profiles.item(1)).center()
                    QTest.mouseClick(self.window.profiles.viewport(),Qt.MouseButton.LeftButton,pos=pos)
                    self.assertEqual(self.window.offset_x.value(),offset)
                    self.assertEqual(self.window.profile_id,'a')
                    after=self.window.inspector_content.grab().toImage()
                    self.assertEqual(before,after)
                finally:
                    gate.set()
                    self.wait(lambda:not self.window.busy)
                reload.assert_not_called()
            self.assertIs(item,self.window.profiles.item(0))
            self.assertEqual(selected,self.window.selected_connector)
            self.assertEqual(artwork,{i:p.cacheKey() for i,p in self.window.display_map.thumbs.items()})
            self.assertEqual(self.window.dirty,applying)
            self.assertEqual(self.window.status_indicator.status,'saved')

    def test_refresh_rotates_and_theme_changes_icon_with_a_transition(self):
        from plasmapaper.appearance import DARK,LIGHT
        self.window.refresh_button.click()
        self.assertEqual(self.window.refresh_button.icon_mode,'spin')
        self.wait(lambda:self.window.refresh_button.icon_mode is None)
        original=self.window.tokens
        previous_icon=self.window.appearance_button.icon().cacheKey()
        self.window.appearance_button.click()
        self.assertIs(self.window.tokens,LIGHT if original is DARK else DARK)
        self.assertNotEqual(previous_icon,self.window.appearance_button.icon().cacheKey())
        self.assertEqual(self.window.appearance_button.icon_mode,'swap')
        self.assertIsNotNone(self.window.theme_overlay)
        self.wait(lambda:self.window.theme_overlay is None and self.window.appearance_button.icon_mode is None)
        self.assertFalse(self.window.dirty)
        self.assertEqual(self.window.maximize_button.iconSize().width(),14)
        self.window.appearance_button.click()
        self.wait(lambda:self.window.theme_overlay is None)
        self.assertIs(self.window.tokens,original)

    def test_save_reveals_only_for_edits_and_collapses_after_undo(self):
        self.assertFalse(self.window.save_button.isVisible())
        self.assertFalse(self.window.save_slot.isVisible())
        self.window.offset_x.setValue(20)
        self.assertTrue(self.window.save_slot.animation.state()==self.window.save_slot.animation.State.Running)
        self.wait(lambda:self.window.save_slot.width()==self.window.save_slot.target_width())
        self.assertTrue(self.window.save_button.isVisible())
        self.window.undo()
        self.wait(lambda:not self.window.save_slot.isVisible())
        self.assertFalse(self.window.save_button.isVisible())
        self.assertFalse(self.window.dirty)

    def test_cancel_profile_switch_restores_no_selection_on_current_desktop(self):
        self.window.offset_x.setValue(20)
        self.modal_flow(lambda:self.window.profiles.setCurrentRow(1),lambda modal:modal.cancel.click())
        self.assertIsNone(self.window.profile_id)
        self.assertEqual(self.window.profiles.currentRow(),-1)
        self.assertTrue(self.window.dirty)

    def test_double_click_an_unselected_profile_applies_in_one_gesture(self):
        self.window.profiles.setCurrentRow(0)
        item=self.window.profiles.item(1)
        pos=self.window.profiles.visualItemRect(item).center()
        with patch('plasmapaper.gui.plasma.apply_wallpapers',return_value=([],[])) as applied:
            QTest.mouseClick(self.window.profiles.viewport(),Qt.MouseButton.LeftButton,pos=pos)
            self.assertIs(self.window.profiles.item(1),item)
            self.assertEqual(self.window.profile_id,'b')
            QTest.mouseDClick(self.window.profiles.viewport(),Qt.MouseButton.LeftButton,pos=pos)
            self.wait(lambda:not self.window.busy)
            applied.assert_called_once()
            self.assertEqual(applied.call_args.args[1]['id'],'b')

    def test_loading_is_inside_the_button_with_no_status_row(self):
        import threading
        gate=threading.Event()
        self.window.offset_x.setValue(20)
        self.wait(lambda:self.window.save_slot.width()==self.window.save_slot.target_width())
        def task():
            gate.wait(2)
        try:
            self.window.run_task(task,lambda _:self.window.report('Saved'),'Saving profile…',self.window.save_button)
            self.app.processEvents()
            glyph=self.window.save_button.indicator
            self.assertIs(glyph.parentWidget(),self.window.save_button)
            self.assertTrue(glyph.isVisible())
            self.assertTrue(self.window.save_button.rect().contains(glyph.geometry()))
            self.assertTrue(self.window.status_row.isHidden())
            self.assertEqual(glyph.status,'saving')
            self.assertTrue(glyph.timer.isActive())
        finally:
            gate.set()
            self.wait(lambda:not self.window.busy)
        self.assertEqual(glyph.status,'saved')
        self.wait(lambda:glyph.morph==1)
        self.window.report('')
        self.wait(lambda:not glyph.isVisible())

    def test_icons_are_official_lucide_assets(self):
        from plasmapaper.appearance import icon,LUCIDE_NAMES
        assets=Path(__import__('plasmapaper.appearance',fromlist=['__file__']).__file__).parent/'assets/lucide'
        for name in LUCIDE_NAMES:
            self.assertTrue((assets/(LUCIDE_NAMES[name]+'.svg')).exists())
            self.assertFalse(icon(name).pixmap(24,24).isNull())

    def test_clean_save_does_not_prompt_or_write(self):
        before=self.store.path.read_bytes()
        self.assertFalse(self.window.save_button.isEnabled())
        with patch.object(self.window,'ask_name') as name:
            self.window.save_only()
            self.window.apply_current()
            name.assert_not_called()
        self.assertEqual(before,self.store.path.read_bytes())
        self.window.offset_x.setValue(20)
        self.assertTrue(self.window.save_button.isEnabled())
        self.window.offset_x.setValue(0)
        self.assertFalse(self.window.dirty)
        self.assertFalse(self.window.save_button.isEnabled())
        with patch('plasmapaper.gui.modals.confirm') as confirm:
            self.assertTrue(self.window.may_discard())
            confirm.assert_not_called()

    def test_undo_redo_across_displays_and_reset_is_one_step(self):
        self.window.offset_x.setValue(20)
        self.window.select_monitor(1)
        self.window.zoom.setValue(150)
        self.window.undo()
        self.assertEqual(self.window.specs[1]['zoom'],1)
        self.assertTrue(self.window.dirty)
        self.window.undo()
        self.assertEqual(self.window.specs[0]['x'],0)
        self.assertFalse(self.window.dirty)
        self.window.redo()
        self.window.redo()
        self.assertEqual(self.window.specs[0]['x'],20)
        self.assertEqual(self.window.specs[1]['zoom'],1.5)
        self.window.offset_y.setValue(50)
        before=copy.deepcopy(self.window.specs)
        self.window.reset_position()
        self.window.undo()
        self.assertEqual(before,self.window.specs)
        self.window.offset_x.setValue(30)
        self.assertFalse(self.window.redo_stack)

    def test_flip_controls_are_per_display_and_restore_with_history(self):
        self.window.profiles.setCurrentRow(0)
        self.window.flip_x.click()
        self.assertTrue(self.window.specs[0]['flip_x'])
        self.assertTrue(self.window.dirty)
        self.window.select_monitor(1)
        self.assertFalse(self.window.flip_x.isChecked())
        self.window.flip_y.click()
        self.assertTrue(self.window.specs[1]['flip_y'])
        self.window.undo()
        self.assertFalse(self.window.flip_y.isChecked())
        self.window.undo()
        self.assertFalse(self.window.dirty)
        self.window.redo();self.window.redo()
        self.window.reset_position()
        self.assertFalse(self.window.flip_y.isChecked())
        self.assertTrue(self.window.specs[0]['flip_x'])
        self.window.undo()
        self.assertTrue(self.window.flip_y.isChecked())
        self.window.save_only();self.wait(lambda:not self.window.busy)
        saved=self.store.load()['profiles'][0]['entries']
        self.assertTrue(saved[0]['spec']['flip_x']);self.assertTrue(saved[1]['spec']['flip_y'])

    def test_flip_controls_fit_compact_window(self):
        self.window.resize(1000,660);self.app.processEvents()
        for button in (self.window.flip_x,self.window.flip_y):
            self.assertGreaterEqual(button.width(),button.minimumSizeHint().width())
            self.assertGreater(button.width(),button.height())
            self.assertFalse(button.toolTip())

    def test_clean_profile_apply_skips_image_import_and_saving_clears_history(self):
        self.window.profiles.setCurrentRow(0)
        with patch('plasmapaper.gui.plasma.apply_wallpapers',return_value=([],[])), patch.object(self.store,'import_image',wraps=self.store.import_image) as imported:
            self.window.apply_current()
            self.wait(lambda:not self.window.busy)
            imported.assert_not_called()
        self.window.offset_x.setValue(25)
        self.window.save_only()
        self.wait(lambda:not self.window.busy)
        self.assertFalse(self.window.dirty)
        self.assertFalse(self.window.undo_stack)
        self.assertFalse(self.window.save_button.isEnabled())
        self.assertEqual(self.window.status_indicator.status,'saved')
        self.wait(lambda:self.window.status_indicator.morph==1)
        self.assertFalse(self.window.status_indicator.timer.isActive())

    def test_profile_switch_reuses_cached_frames_and_keeps_artwork(self):
        self.wait(lambda:not self.window.preview_worker)
        previous=dict(self.window.display_map.thumbs)
        self.window.profiles.setCurrentRow(0)
        self.assertEqual(self.window.display_map.thumbs,previous)
        with patch('plasmapaper.gui.compose',wraps=__import__('plasmapaper.gui',fromlist=['compose']).compose) as composed:
            self.window.make_previews()
            self.wait(lambda:not self.window.preview_worker)
            composed.assert_not_called()

    def test_preview_survives_buffer_collection_and_keyboard_monitor_selection(self):
        import gc
        gc.collect()
        self.window.grab().save(str(self.root/'paint.png'))
        QTest.keyClick(self.window.display_map,Qt.Key.Key_Right)
        self.assertEqual(self.window.display_map.index,1)
        self.assertIn('1080 × 1920',self.window.details.text())
        self.assertEqual(len(self.window.display_map.thumbs),2)

    def test_keyboard_profile_selection_and_save_import(self):
        self.window.profiles.setCurrentRow(0)
        QTest.keyClick(self.window.profiles,Qt.Key.Key_Down)
        self.assertEqual(self.window.profile_id,'b')
        self.window.offset_x.setValue(40)
        self.window.save_only()
        self.wait(lambda:not self.window.busy)
        saved=next(p for p in self.store.load()['profiles'] if p['id']=='b')
        self.assertEqual(saved['entries'][0]['spec']['x'],40)
        self.assertIn('/originals/',saved['entries'][0]['spec']['image'])
        self.assertEqual(self.store.load()['active'],None)
        self.assertFalse(self.window.dirty)

    def test_profile_context_menu_after_rebuilding_selection(self):
        item=self.window.profiles.item(1)
        pos=self.window.profiles.visualItemRect(item).center()
        with patch('plasmapaper.gui.QMenu.exec') as menu:
            self.window.profile_menu(pos)
        self.assertEqual(self.window.profile_id,'b')
        menu.assert_called_once()

    def test_save_apply_runs_without_resident_service(self):
        self.window.profiles.setCurrentRow(0)
        with patch('plasmapaper.plasma.write_native',return_value=[{'connector':'DP-1'},{'connector':'HDMI-1'}]) as write:
            self.window.apply_current()
            self.wait(lambda:not self.window.busy)
            self.assertEqual(write.call_count,1)
            self.assertEqual(self.store.load()['active'],'a')
            self.assertTrue(self.window.status_row.isHidden())
            self.assertEqual(self.window.apply_button.indicator.status,'saved')
        self.assertIsNone(self.window.worker)

    def test_canvas_selection_and_zoom_stay_in_sync(self):
        self.window.display_map.grab()
        QTest.mouseClick(self.window.display_map,Qt.MouseButton.LeftButton,pos=self.window.display_map.rects[1].center().toPoint())
        self.assertEqual(self.window.display_map.index,1)
        self.assertEqual(self.window.inspector_title.text(),'Display 2')
        self.window.zoom.setValue(150)
        self.assertEqual(self.window.zoom_slider.value(),150)
        self.assertEqual(self.window.specs[1]['zoom'],1.5)
        QTest.mouseClick(self.window.zoom_slider,Qt.MouseButton.LeftButton,pos=QPoint(self.window.zoom_slider.width()//2,11))
        self.assertAlmostEqual(self.window.zoom.value(),255,delta=2)
        self.assertEqual(self.window.state_badge.text(),'Unsaved')

    def test_appearance_and_resize_preserve_profile(self):
        before=self.store.path.read_bytes()
        self.window.resize(1000,660)
        self.window.toggle_appearance()
        self.app.processEvents()
        self.assertFalse(self.window.dirty)
        self.assertEqual(before,self.store.path.read_bytes())
        inspector=self.window.inspector_content
        viewport=inspector.parentWidget()
        self.assertLessEqual(inspector.width(),viewport.width())
        self.assertEqual(self.window.width(),1000)
        self.assertFalse(self.window.grab().isNull())

    def test_custom_titlebar_maximize_restore_and_move(self):
        from unittest.mock import Mock
        self.assertTrue(self.window.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertEqual(len(self.window.resize_grips),8)
        QTest.mouseDClick(self.window.title_bar,Qt.MouseButton.LeftButton,pos=QPoint(400,20))
        self.app.processEvents()
        self.assertTrue(self.window.isMaximized())
        self.assertEqual(self.window.maximize_button.accessibleName(),'Restore')
        self.assertTrue(all(not grip.isVisible() for grip in self.window.resize_grips))
        QTest.mouseClick(self.window.maximize_button,Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertFalse(self.window.isMaximized())
        handle=Mock()
        handle.startSystemMove.return_value=True
        with patch.object(self.window,'windowHandle',return_value=handle):
            QTest.mousePress(self.window.title_bar,Qt.MouseButton.LeftButton,pos=QPoint(400,20))
            QTest.mouseRelease(self.window.title_bar,Qt.MouseButton.LeftButton,pos=QPoint(400,20))
        handle.startSystemMove.assert_called_once()

    def test_button_proportions_padding_and_no_tooltips(self):
        from PyQt6.QtWidgets import QPushButton, QWidget
        def check():
            for button in self.window.findChildren(QPushButton):
                if not button.isVisible():continue
                self.assertGreaterEqual(button.width(),button.height(),button.text() or button.accessibleName())
                if button.text() and not button.property('iconOnly'):
                    text_width=button.fontMetrics().horizontalAdvance(button.text())
                    self.assertGreaterEqual(button.width()-text_width,32,button.text())
            for widget in self.window.findChildren(QWidget):
                self.assertEqual(widget.toolTip(),'')
        check()
        self.modal_flow(lambda:self.window.ask_name('Evening'),lambda modal:(check(),modal.reject()))

    def test_both_displays_stay_visible_when_selection_changes(self):
        self.window.display_map.grab()
        before=[r.getRect() for r in self.window.display_map.rects]
        self.assertEqual(len(before),2)
        self.window.offset_x.setValue(30)
        self.window.display_map.grab()
        QTest.mouseClick(self.window.display_map,Qt.MouseButton.LeftButton,pos=self.window.display_map.rects[1].center().toPoint())
        self.window.display_map.grab()
        self.assertEqual([r.getRect() for r in self.window.display_map.rects],before)
        self.assertTrue(all(not r.isEmpty() for r in self.window.display_map.rects))
        self.assertEqual(self.window.offset_x.value(),0)
        self.window.display_map.grab()
        QTest.mouseClick(self.window.display_map,Qt.MouseButton.LeftButton,pos=self.window.display_map.rects[0].center().toPoint())
        self.assertEqual(self.window.offset_x.value(),30)
        self.assertTrue(self.window.dirty)

    def test_selected_display_survives_profile_switch(self):
        self.window.select_monitor(1)
        self.window.profiles.setCurrentRow(0)
        self.assertEqual(self.window.display_map.index,1)
        self.assertEqual(self.window.inspector_title.text(),'Display 2')

    def test_display_labels_only_in_selected_sidebar(self):
        self.window.display_map.grab()
        for i,m in enumerate(self.live):
            rect=self.window.display_map.rects[i]
            QTest.mouseClick(self.window.display_map,Qt.MouseButton.LeftButton,pos=rect.center().toPoint())
            self.assertIn(m['connector'],self.window.display_identity.text())
            self.assertIn(m['model'],self.window.display_identity.text())
            image=self.window.display_map.grab().toImage()
            self.assertEqual(image.pixelColor(round(rect.x()+12),round(rect.y()+12)).name(),'#2255aa')

    def modal_flow(self,operation,interaction):
        from PyQt6.QtCore import QTimer
        errors=[]
        def handle():
            modal=self.window.modal
            try:
                self.assertIsNotNone(modal)
                self.assertFalse(modal.isWindow())
                self.assertIs(modal.window(),self.window)
                interaction(modal)
            except Exception as exc:
                errors.append(exc)
                if modal:modal.reject()
        QTimer.singleShot(50,handle)
        result=operation()
        if errors:raise errors[0]
        self.assertIsNone(self.window.modal)
        return result

    def test_name_modal_is_inside_window_and_validates(self):
        from PyQt6.QtWidgets import QLineEdit
        def interact(modal):
            edit=modal.card.findChild(QLineEdit)
            self.assertFalse(self.window.apply_button.isEnabled())
            QTest.keyClick(edit,Qt.Key.Key_Tab)
            self.assertTrue(modal.card.isAncestorOf(QApplication.focusWidget()))
            self.window.resize(1000,660)
            self.app.processEvents()
            self.assertEqual(modal.geometry(),self.window.centralWidget().rect())
            edit.clear();modal.accept()
            self.assertTrue(modal.error.isVisible())
            edit.setText('Night')
            QTest.keyClick(edit,Qt.Key.Key_Return)
        result=self.modal_flow(lambda:self.window.ask_name('Evening'),interact)
        self.assertEqual(result,'Night')

    def test_discard_modal_escape_keeps_edits(self):
        self.window.offset_x.setValue(10)
        before=self.store.path.read_bytes()
        result=self.modal_flow(self.window.may_discard,lambda modal:QTest.keyClick(modal.cancel,Qt.Key.Key_Escape))
        self.assertFalse(result)
        self.assertTrue(self.window.dirty)
        self.assertEqual(before,self.store.path.read_bytes())

    def test_native_image_picker_and_embedded_color_picker(self):
        from PyQt6.QtWidgets import QLineEdit
        with patch('plasmapaper.gui.QFileDialog.getOpenFileName',return_value=(str(self.image),'')) as picker:
            self.window.choose_image()
            picker.assert_called_once()
        self.assertIsNone(self.window.modal)
        self.assertEqual(self.window.specs[0]['image'],str(self.image))
        def color(modal):
            edit=modal.card.findChild(QLineEdit)
            edit.setText('#123456');modal.accept()
        self.modal_flow(self.window.choose_color,color)
        self.assertEqual(self.window.color,'#123456')
        self.assertEqual(self.window.specs[0]['color'],'#123456')

    def test_delete_modal_cancel_preserves_profile(self):
        self.window.profiles.setCurrentRow(0)
        before=self.store.path.read_bytes()
        self.modal_flow(self.window.delete,lambda modal:modal.cancel.click())
        self.assertEqual(before,self.store.path.read_bytes())

    def test_screen_outline_stays_inside_screen(self):
        self.window.display_map.grab()
        rect=self.window.display_map.rects[0]
        x=round(rect.left())-3
        y=round(rect.center().y())
        for index in (0,1):
            self.window.select_monitor(index)
            image=self.window.display_map.grab().toImage()
            self.assertEqual(image.pixelColor(x,y).name(),'#2255aa')


if __name__=='__main__':unittest.main()
