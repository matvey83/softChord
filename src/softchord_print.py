"""Printing and PDF export: page setup, the export dialog, and drawing a song onto a page."""

import os
import sys
import traceback

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt
from PyQt6.QtPrintSupport import QPrinter, QPrintDialog

from softchord_chords import auto_detected_key_labels
from softchord_layout import QtDocumentLayout, SongLayout
import softchord_pdf_dialog_ui


class PdfOptions:

    def __init__(self):
        self.left_margin = 0.5
        self.right_margin = 0.5
        self.top_margin = 0.5
        self.bottom_margin = 0.5
        self.alternate_margins = False
        self.print_4_per_page = False
        self.generate_table_of_contents = False
        self.print_song_num = True
        self.print_song_title = False
        self.print_song_key = True
        self.print_song_comment = True  # Usually "Pesn' Vozhrozhdeniya" number
        self.page_width = 8.5
        self.page_height = 11.0


def fit_scale_ratio(content_width, content_height, target_width, target_height,
                    zoom_factor):
    """How much to shrink the song so it fits the page. 1.0 means it already fits.

    The content size is the on-screen document, which already includes zoom.
    The returned number is the one shown in the export dialog. Painting
    divides it by the zoom again. The header line is not part of this size.
    """
    content_width /= zoom_factor
    content_height /= zoom_factor
    ratio = max(content_width / target_width, content_height / target_height)
    if ratio > 1.0:
        return 1.0 / ratio
    return 1.0


def song_target_size(page_width, page_height, left, right, top, bottom,
                     four_per_page):
    """Width and height of the area one copy of the song is painted into."""
    if four_per_page:
        page_width = page_width // 2
        page_height = page_height // 2
        return (int(page_width - left - right), int(page_height - top - bottom))
    return (page_width - left - right, page_height - top - bottom)


def song_document_size(song):
    """Width and height of the song text, in document units."""
    return QtDocumentLayout.content_size(song.doc)


def single_song_fit_scale(song, page_width, page_height, left_in, right_in,
                          top_in, bottom_in, four_per_page, zoom_factor):
    """Fit scale for one song, or None when the printable area is empty."""
    target_width, target_height = song_target_size(
        page_width, page_height, left_in * 72.0, right_in * 72.0,
        top_in * 72.0, bottom_in * 72.0, four_per_page)
    if target_width <= 0 or target_height <= 0:
        return None
    content_width, content_height = song_document_size(song)
    return fit_scale_ratio(content_width, content_height, target_width,
                           target_height, zoom_factor)


def scale_message(scale_ratio):
    """Label text for one song's fit scale. None means the page area is empty."""
    if scale_ratio is None:
        return "The page is too small to fit this song."
    percent = scale_ratio * 100.0
    if percent >= 99.95:
        return "The song fits the page at 100%."
    return "The song will be scaled to %.1f%% to fit the page." % percent


def export_printer(page_width_in, page_height_in, four_per_page,
                   output_file=None, native_on_mac=False):
    """A printer set up the way PDF export paints a page.

    Four copies use a sheet twice as wide and twice as tall, and each copy
    is then painted into one quarter. On macOS, one-file export uses PDF
    output. One-file-per-song export uses the native format.
    """
    printer = QPrinter()
    if four_per_page:
        size = QtCore.QSizeF(page_width_in * 2.0, page_height_in * 2.0)
    else:
        size = QtCore.QSizeF(page_width_in, page_height_in)
    printer.setPageSize(QtGui.QPageSize(size, QtGui.QPageSize.Unit.Inch))
    printer.setFullPage(True)
    printer.setPageOrientation(QtGui.QPageLayout.Orientation.Portrait)
    if output_file:
        printer.setOutputFileName(output_file)
    if sys.platform == "win32":
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    elif sys.platform == "darwin":
        if native_on_mac:
            printer.setOutputFormat(QPrinter.OutputFormat.NativeFormat)
        else:
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    return printer


class PdfDialog(QtWidgets.QDialog):
    """
    Dialog for allowing the user to set up printing and PDF export options.
    """

    def __init__(self, app):
        super().__init__(app.win)

        self.app = app
        self.ui = softchord_pdf_dialog_ui.Ui_Dialog()
        self.ui.setupUi(self)

        self.ui.left_margin_ef.setValidator(
            QtGui.QDoubleValidator(0, 1000000000, 5, self))
        self.ui.right_margin_ef.setValidator(
            QtGui.QDoubleValidator(0, 1000000000, 5, self))
        self.ui.top_margin_ef.setValidator(
            QtGui.QDoubleValidator(0, 1000000000, 5, self))
        self.ui.bottom_margin_ef.setValidator(
            QtGui.QDoubleValidator(0, 1000000000, 5, self))
        self.ui.page_width_ef.setValidator(
            QtGui.QDoubleValidator(0, 1000000000, 5, self))
        self.ui.page_height_ef.setValidator(
            QtGui.QDoubleValidator(0, 1000000000, 5, self))

        self._scale_song = None
        self._scale_printer = None
        self._native_on_mac = False
        self._scale_inputs_connected = False

    def display(self, pdf_options, single_pdf_export, song=None, printer=None,
                native_on_mac=False):
        """
        Display a dialog that alters the PdfOptions if OK is pressed.
        Returns False if user pressed Cancel.

        song is set for a one-song print or PDF export. The dialog then
        shows the fit scale and updates it as the page settings change.
        printer is the printer chosen in the system print dialog. PDF
        export leaves it empty and uses the page size fields instead.
        """

        self.ui.left_margin_ef.setText(str(pdf_options.left_margin))
        self.ui.right_margin_ef.setText(str(pdf_options.right_margin))
        self.ui.top_margin_ef.setText(str(pdf_options.top_margin))
        self.ui.bottom_margin_ef.setText(str(pdf_options.bottom_margin))

        self.ui.page_width_ef.setText(str(pdf_options.page_width))
        self.ui.page_height_ef.setText(str(pdf_options.page_height))

        self.ui.alternate_margins_box.setChecked(pdf_options.alternate_margins)
        self.ui.print_4_per_page_box.setChecked(pdf_options.print_4_per_page)
        self.ui.generate_table_of_contents_box.setChecked(
            pdf_options.generate_table_of_contents)
        self.ui.print_song_num_box.setChecked(pdf_options.print_song_num)
        self.ui.print_song_title_box.setChecked(pdf_options.print_song_title)
        self.ui.print_song_key_box.setChecked(pdf_options.print_song_key)
        self.ui.print_song_comment_box.setChecked(
            pdf_options.print_song_comment)

        # Allow table of contents only when generating one PDF for multiple songs:
        if not single_pdf_export:
            self.ui.generate_table_of_contents_box.setChecked(False)
            self.ui.generate_table_of_contents_box.setVisible(False)

        if song is not None:
            self.showSongScale(song, printer, native_on_mac)
        else:
            self.ui.scale_label.hide()

        self.show()
        self.raise_()
        out = self.exec()
        if out:  # OK pressed:
            # FIXME what if the user entered ""?
            pdf_options.left_margin = float(self.ui.left_margin_ef.text())
            pdf_options.right_margin = float(self.ui.right_margin_ef.text())
            pdf_options.top_margin = float(self.ui.top_margin_ef.text())
            pdf_options.bottom_margin = float(self.ui.bottom_margin_ef.text())
            pdf_options.page_width = float(self.ui.page_width_ef.text())
            pdf_options.page_height = float(self.ui.page_height_ef.text())
            pdf_options.alternate_margins = self.ui.alternate_margins_box.isChecked(
            )
            pdf_options.print_4_per_page = self.ui.print_4_per_page_box.isChecked(
            )
            pdf_options.generate_table_of_contents = self.ui.generate_table_of_contents_box.isChecked(
            )
            pdf_options.print_song_num = self.ui.print_song_num_box.isChecked()
            pdf_options.print_song_title = self.ui.print_song_title_box.isChecked(
            )
            pdf_options.print_song_key = self.ui.print_song_key_box.isChecked()
            pdf_options.print_song_comment = self.ui.print_song_comment_box.isChecked(
            )

            return True
        else:
            # Cancel pressed
            return False

    def showSongScale(self, song, printer=None, native_on_mac=False):
        """Show the fit scale for one song and keep it current."""
        self._scale_song = song
        self._scale_printer = printer
        self._native_on_mac = native_on_mac
        was_hidden = self.ui.scale_label.isHidden()
        self.ui.scale_label.show()
        self.updateScaleLabel()
        if was_hidden:
            extra = self.ui.scale_label.sizeHint().height() + 8
            self.resize(self.width(), self.height() + extra)
        if self._scale_inputs_connected:
            return
        for edit in (self.ui.left_margin_ef, self.ui.right_margin_ef,
                     self.ui.top_margin_ef, self.ui.bottom_margin_ef,
                     self.ui.page_width_ef, self.ui.page_height_ef):
            edit.textChanged.connect(self.onScaleInputsChanged)
        self.ui.print_4_per_page_box.toggled.connect(self.onScaleInputsChanged)
        self._scale_inputs_connected = True

    def onScaleInputsChanged(self, _value=None):
        self.updateScaleLabel()

    def updateScaleLabel(self):
        """Refresh the fit-scale label from the fields currently on screen."""
        if self._scale_song is None:
            return
        margins = self._read_inches()
        if margins is None:
            self.ui.scale_label.setText("Enter the page size to see the scale.")
            return
        left, right, top, bottom, page_width, page_height = margins
        four_per_page = self.ui.print_4_per_page_box.isChecked()
        if self._scale_printer is not None:
            # The system print dialog already chose the paper.
            page_px_width = self._scale_printer.width()
            page_px_height = self._scale_printer.height()
        else:
            printer = export_printer(page_width, page_height, four_per_page,
                                     native_on_mac=self._native_on_mac)
            page_px_width = printer.width()
            page_px_height = printer.height()
        scale = single_song_fit_scale(
            self._scale_song, page_px_width, page_px_height, left, right, top,
            bottom, four_per_page, self.app.zoom_factor)
        self.ui.scale_label.setText(scale_message(scale))

    def _read_inches(self):
        """Page size and margins from the fields, or None if one is not a number."""
        try:
            return (
                float(self.ui.left_margin_ef.text()),
                float(self.ui.right_margin_ef.text()),
                float(self.ui.top_margin_ef.text()),
                float(self.ui.bottom_margin_ef.text()),
                float(self.ui.page_width_ef.text()),
                float(self.ui.page_height_ef.text()),
            )
        except ValueError:
            return None


class SongbookPrint:
    """Mixin: print, PDF export, and drawing a song onto a page or the screen."""

    def printSelectedSongs(self):
        """
        Bring up a print dialog box.
        """

        self._flushCurrentSong()

        if not self.songs_model.rowCount():
            self.error("There are no songs to print")
            return

        printer = QPrinter()
        printer.setFullPage(True)
        #printer.setPageSize(QPageSize.Letter)
        printer.setPageOrientation(QtGui.QPageLayout.Orientation.Portrait)

        print_dialog = QPrintDialog(printer, self.win)
        if print_dialog.exec():  # accepted
            song_ids = self.getSelectedSongIds()
            if not song_ids:
                # No selection, print the whole song book
                song_ids = self.songs_model.getAllSongIds()

            ok = PdfDialog(self).display(
                self.pdf_options,
                single_pdf_export=True,
                song=self.singleExportSong(song_ids),
                printer=printer)
            if not ok:
                return

            try:
                self.printSongsToPrinter(song_ids, printer,
                                                       "Printing...")
                self.note("Sent to printer")
            except Exception as err:
                self.error("Error printing:\n\n%s " % traceback.format_exc())

    def printSongsToPrinter(self, song_ids, printer, progress_message):
        """
        Paint the given songs to the specified QPriner instance.
        
        Will display an error dialog on error.
        """
        # TODO factor out duplication with exportToMultiplePdfs()

        print_editor = self.createPrintEditor()
        progress = QtWidgets.QProgressDialog(progress_message, "Abort", 0,
                                             len(song_ids), self.win)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        # Open the progress dialog right away:
        progress.setMinimumDuration(0)

        try:
            painter = QtGui.QPainter()
            if not painter.begin(printer):
                raise IOError("Failed to open the output file for writing")

            num_printed = 0
            page_num = 0

            num_table_of_contents_pages = 0
            if self.pdf_options.generate_table_of_contents:

                lyrics_height = self.lyrics_font_metrics.height()
                printable_height = self.getPrintableHeight(printer)

                max_songs_per_page = int(printable_height // lyrics_height)

                # FIXME use smaller font size for table of contents
                # FIXME Do not leave less than ~10 song titles per page.

                table_of_contents_lines = []
                for song_id in song_ids:
                    title, num = self.songs_model.getTitleAndNumFromId(song_id)
                    if num != -1:
                        table_of_contents_lines.append((title, num))

                # Sort by song name:
                # FIXME remove the leading "The", "A", etc:
                table_of_contents_lines.sort()

                # Split the table of contents into pages:
                table_of_contents_pages = []
                curr_page = []
                for curr_line in table_of_contents_lines:
                    curr_page.append(curr_line)
                    if len(curr_page) == max_songs_per_page:
                        table_of_contents_pages.append(curr_page)
                        curr_page = []
                if curr_page:
                    table_of_contents_pages.append(curr_page)

                painter.setFont(self.lyrics_font)
                for lines in table_of_contents_pages:
                    page_num += 1
                    if page_num != 1:
                        if not printer.newPage():
                            raise IOError(
                                "Failed to flush page to disk, disk full?")
                    self.printTableOfConentsPage(lines, printer, painter,
                                                 page_num)

                num_table_of_contents_pages = len(table_of_contents_pages)

            if num_table_of_contents_pages % 2:
                # Odd number of table of contents pages. Inseart a blank line:
                page_num += 1
                if not printer.newPage():
                    raise IOError("Failed to flush page to disk, disk full?")

            min_scale_ratio = 1.0

            for song_id in song_ids:
                if progress.wasCanceled():
                    break

                page_num += 1
                if page_num != 1:
                    if not printer.newPage():
                        raise IOError(
                            "Failed to flush page to disk, disk full?")

                song = self._songForOutput(song_id)

                # Set this song's document (will be reset later):
                # NOTE: Messing with this stuff may cause the app to crash on Windows (compiled)
                QtDocumentLayout.show_document(print_editor, song.doc)

                scale_ratio = self.printSong(song, printer, painter, print_editor, page_num)
                if scale_ratio < min_scale_ratio:
                    min_scale_ratio = scale_ratio

                num_printed += 1
                progress.setValue(num_printed)

            painter.end()

            self.reportScaleRatio(min_scale_ratio, len(song_ids))

        except IOError as err:
            self.error(str(err))
            return 0

        except Exception as err:
            raise

        progress.setValue(len(song_ids))

        return num_printed

    def printSong(self, song, printer, painter, editor, page_num):
        # NOTE: The song's document should already be in the editor for this to work!

        # Figure out what the margins should be:
        # Convert to points (from inches):
        left_margin = self.pdf_options.left_margin * 72.0
        right_margin = self.pdf_options.right_margin * 72.0
        top_margin = self.pdf_options.top_margin * 72.0
        bottom_margin = self.pdf_options.bottom_margin * 72.0

        # orig_document = self.editor.document().clone()

        if self.pdf_options.alternate_margins and not page_num % 2:
            # If alternating margins and this is an even page:
            left_margin, right_margin = right_margin, left_margin

        page_width = printer.width()  #- 300
        page_height = printer.height()  #- 300
        song_width, song_height = song_target_size(
            page_width, page_height, left_margin, right_margin, top_margin,
            bottom_margin, self.pdf_options.print_4_per_page)

        if self.pdf_options.print_4_per_page:
            page_width = page_width // 2
            page_height = page_height // 2
            for (x, y) in ((0, 0), (0, 1), (1, 0), (1, 1)):
                song_top = top_margin + y * page_height
                song_left = left_margin + x * page_width

                # FIXME either use QRectF or use integers instead of floats
                paint_rect = QtCore.QRect(int(song_left), int(song_top),
                                          song_width, song_height)
                scale_ratio = self.drawSongToRect(song,
                                                  painter,
                                                  editor,
                                                  paint_rect,
                                                  exporting=True)
        else:
            paint_rect = QtCore.QRectF(left_margin, top_margin, song_width,
                                      song_height)
            scale_ratio = self.drawSongToRect(song,
                                              painter,
                                              editor, 
                                              paint_rect,
                                              exporting=True)

        return scale_ratio

    # FIXME FIXME Re-factor out the common code from these two methods!

    def printTableOfConentsPage(self, lines, printer, painter, page_num):
        """
        Print the given table of contents pages to the given printer/painter.
        page_num is used to determine whether to use alternate margins.
        """

        # Figure out what the margins should be:
        # Convert to points (from inches):
        left_margin = self.pdf_options.left_margin * 72.0
        right_margin = self.pdf_options.right_margin * 72.0
        top_margin = self.pdf_options.top_margin * 72.0
        bottom_margin = self.pdf_options.bottom_margin * 72.0

        if self.pdf_options.alternate_margins and not page_num % 2:
            # If alternating margins and this is an even page:
            left_margin, right_margin = right_margin, left_margin

        width = printer.width()  #- 300
        height = printer.height()  #- 300

        if self.pdf_options.print_4_per_page:
            width = width // 2
            height = height // 2
            for (x, y) in ((0, 0), (0, 1), (1, 0), (1, 1)):
                song_width = width - left_margin - right_margin
                song_height = height - top_margin - bottom_margin

                song_top = top_margin + y * height
                song_left = left_margin + x * width

                paint_rect = QtCore.QRect(int(song_left), int(song_top), int(song_width),
                                          int(song_height))
                self.drawTableOfContentsPageToRect(lines, painter, paint_rect)
        else:
            song_width = width - left_margin - right_margin
            song_height = height - top_margin - bottom_margin
            song_top = top_margin
            song_left = left_margin
            paint_rect = QtCore.QRect(song_left, song_top, song_width,
                                      song_height)
            self.drawTableOfContentsPageToRect(lines, painter, paint_rect)

    # FIXME combine this code with the margin code aboce:

    def getPrintableHeight(self, printer):

        top_margin = self.pdf_options.top_margin * 72
        bottom_margin = self.pdf_options.bottom_margin * 72

        height = printer.height()  #- 300
        if self.pdf_options.print_4_per_page:
            height = height / 2.0

        return height - top_margin - bottom_margin

    def exportToSinglePdf(self, pdf_file=None):
        """
        Exports the selected songs to a PDF file.
        """

        self._flushCurrentSong()

        song_ids = self.getSelectedSongIds()
        if not song_ids:
            # No selection, export all songs:
            song_ids = self.songs_model.getAllSongIds()

        if not pdf_file:
            ok = PdfDialog(self).display(
                self.pdf_options,
                single_pdf_export=True,
                song=self.singleExportSong(song_ids))
            if not ok:
                return

            if len(song_ids) == 1:
                suggested_path = os.path.join(QtCore.QDir.home().path(),
                                              self.current_song.title + ".pdf")
            else:
                suggested_path = QtCore.QDir.home().path()

            pdf_file, _ = QtWidgets.QFileDialog.getSaveFileName(
                self.win,
                "Save PDF file as:",
                suggested_path,
                "PDF format (*.pdf)",
            )

            if not pdf_file:
                # User cancelled
                return

        self.setWaitCursor()
        try:
            printer = export_printer(self.pdf_options.page_width,
                                     self.pdf_options.page_height,
                                     self.pdf_options.print_4_per_page,
                                     output_file=pdf_file)
            self.printSongsToPrinter(song_ids, printer,
                                                   "Exporting to PDF...")

        except Exception as err:
            self.restoreCursor()
            self.error("Error exporting:\n\n%s " % traceback.format_exc())
        else:
            self.restoreCursor()

    def exportToMultiplePdfs(self):
        """
        Exports the selected songs, each to its own PDF file.
        """
        # TODO factor out duplication with printSongsToPrinter()

        self._flushCurrentSong()

        song_ids = self.getSelectedSongIds()
        if len(song_ids) == 0:
            # No song is selected, export all.
            song_ids = self.songs_model.getAllSongIds()

        ok = PdfDialog(self).display(
            self.pdf_options,
            single_pdf_export=False,
            song=self.singleExportSong(song_ids),
            native_on_mac=True)
        if not ok:
            return

        suggested_dir = QtCore.QDir.home().path()
        dir = QtWidgets.QFileDialog.getExistingDirectory(
            self.win,
            "Save PDF file in directory:",
            suggested_dir,
        )
        if not dir:
            # User cancelled
            return
        
        print_editor = self.createPrintEditor()

        progress = QtWidgets.QProgressDialog("Exporting to PDFs...", "Abort", 0,
                                             len(song_ids), self.win)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        # Open the progress dialog right away:
        progress.setMinimumDuration(0)

        min_scale_ratio = 1.0
        for i, song_id in enumerate(song_ids):
            progress.setValue(i)

            if progress.wasCanceled():
                break

            song = self._songForOutput(song_id)

            # Set this song's document (will be reset later):
            # NOTE: Messing with this stuff may cause the app to crash on Windows (compiled)
            QtDocumentLayout.show_document(print_editor, song.doc)

            pdf_file = os.path.join(dir, song.title + ".pdf")

            try:
                printer = export_printer(self.pdf_options.page_width,
                                         self.pdf_options.page_height,
                                         self.pdf_options.print_4_per_page,
                                         output_file=pdf_file,
                                         native_on_mac=True)

                painter = QtGui.QPainter()
                if not painter.begin(printer):
                    raise IOError("Failed to open the output file for writing")

                # Always print the song as if to the first page, when exporting to multiple PDFs:
                scale_ratio = self.printSong(song, printer, painter, print_editor, 1)
                if scale_ratio < min_scale_ratio:
                    min_scale_ratio = scale_ratio

                painter.end()

            except Exception as err:
                self.restoreCursor()
                self.error("Error generating PDF:\n%s" % str(err))
                raise

        progress.setValue(i + 1)  # Close the progress dialog

        self.reportScaleRatio(min_scale_ratio, len(song_ids))


    def reportScaleRatio(self, min_scale_ratio, num_songs):
        """Tell the user when a multi-song export had to shrink a song.

        One song shows its scale in the export settings before export.
        """
        if num_songs <= 1 or min_scale_ratio == 1.0:
            return
        scale_percent = min_scale_ratio * 100.0
        self.info(
            "Some songs were scaled down up to %.1f%% to fit the page."
            % scale_percent)

    def createPrintEditor(self):
        # softchord_session imports this module, so import the editor here.
        from softchord_session import CustomTextEdit
        print_editor = CustomTextEdit(self)
        print_editor.setLineWrapMode(
            QtWidgets.QTextEdit.LineWrapMode.NoWrap)
        print_editor.setFont(self.lyrics_font)
        return print_editor

    def _drawSongToPainter(self, song, painter, editor, exporting=False):
        """
        Draw the given song to the given painter.
        Always draws the main text and chords.
        When not exporting, draws selection rects as well.
        When exporting, optionally draws song num and/or title.
        """

        # NOTE: Everything here is unscaled (original font sizes, etc)

        if not exporting:
            hover_brush = QtGui.QColor("light grey")

            # Draw any selection rects:
            if self.hover_char_num != None:
                char_rect, chord_rect = self.getCharRects(
                    editor, self.hover_char_num)

                # Mouse is currently hovering over this letter:
                # Draw a hover rectangle:
                painter.fillRect(char_rect, hover_brush)
                if chord_rect:
                    painter.fillRect(chord_rect, hover_brush)

            selected_nums = set(self.selected_chord_nums)
            if self.selected_char_num != None:
                selected_nums.add(self.selected_char_num)
            for char_num in selected_nums:
                char_rect, chord_rect = self.getCharRects(editor, char_num)

                # The selected letter and its chord, as in the web app.
                self.drawSelection(painter, char_rect, chord_rect)

        # Chord boxes come from the editor viewport. Export draws the lyrics
        # at the document origin, so shift the boxes by the scroll offset.
        # A painter translate here would move the lyrics too: an SVG does not
        # put that translate back the way a bitmap painter does.
        scroll_x = 0.0
        scroll_y = 0.0
        if exporting:
            scroll_x = editor.horizontalScrollBar().value()
            scroll_y = editor.verticalScrollBar().value()

        doc_layout = QtDocumentLayout(editor)
        layout = SongLayout.place(doc_layout, song.chordsOnLetters(),
                                  self.getHeightsWithChords, self.getChordWidth,
                                  lambda chord: chord.getChordText())
        for placed in layout.placed:
            painter.setFont(self.chords_font)

            # On Windows, selected text is drawn in white:
            #if chord.character_num == self.selected_char_num and self.on_windows:
            #    painter.setPen(self.white_color)
            #else:
            painter.setPen(self.chordColorFor(placed))

            if placed.chord_rect:
                self.drawChord(
                    painter, placed.chord_rect.translated(scroll_x, scroll_y),
                    placed.chord_text)
            else:
                print('no chord rect!')

        # Draw the lyrics document:

        painter.setFont(self.lyrics_font)
        painter.setPen(self.lyrics_color)
        doc_layout.draw_lyrics(painter, apply_scroll=not exporting)

    def drawSongToRect(self, song, output_painter, editor, rect, exporting=False):
        """
        Draws the current song text to the specified rect.

        exporting - whether we are drawing to a PDF/Print instead of the screen.
        
        When "exporting", the selection/inert cursor are not drawn, and the song number
        IS drawn.
        """

        # FIXME will not account for chord text:
        pic_right, pic_bottom = song_document_size(song)
        # FIXME this does not account for the header line and the first chords line

        # Figure out what the scaling factor should be:
        if not exporting:
            # Painting to screen, zoom factor is already applied to font size
            scale_ratio = 1.0
            actual_scale_ratio = None
        else:
            # Exporting, make sure the song fits into the specified <rect>.
            # Do not make songs any bigger. Painting then undoes the zoom.
            actual_scale_ratio = fit_scale_ratio(
                pic_right, pic_bottom, rect.width(), rect.height(),
                self.zoom_factor)
            scale_ratio = actual_scale_ratio / self.zoom_factor

        # Height of the header line:
        lyrics_height = self.lyrics_font_metrics.height()

        # Print song number and/or title to the header (first) line:
        header_list = []

        if exporting:
            if self.pdf_options.print_song_num and song.number != -1:
                header_list.append(str(song.number))

            if self.pdf_options.print_song_comment and song.subtitle:
                header_list.append(song.subtitle)

            if self.pdf_options.print_song_key:
                labels = auto_detected_key_labels(song._regions)
                if labels:
                    header_list.append("Key: " + ", ".join(labels))

            if self.pdf_options.print_song_title and song.title:
                header_list.append(song.title)

        # Go to songs's reference frame:
        output_painter.translate(rect.left(), rect.top())
        output_painter.scale(scale_ratio, scale_ratio)

        # Offset the editor margins when exporting:
        if exporting:
            output_painter.translate(-self.doc_editor_offset,
                                     -self.doc_editor_offset)

        if header_list:
            # Combine the song number string, song key, song subtitle, and/or song title string:
            header_str = "  ".join(header_list)
            output_painter.setFont(self.lyrics_font)

            x = 5.0  # For some reason needed for alignment
            y = 0.0

            # FIXME what if the title is too long?
            header_rect = QtCore.QRectF(x, y, 1000.0, lyrics_height)
            output_painter.drawText(header_rect, Qt.AlignmentFlag.AlignLeft, header_str)

            output_painter.translate(0.0, lyrics_height)

        # Draw the song lyrics and chirds:
        self._drawSongToPainter(song, output_painter, editor, exporting)

        if header_list:
            output_painter.translate(0.0, -lyrics_height)

        # Revert the editor margins when exporting:
        if exporting:
            output_painter.translate(self.doc_editor_offset,
                                     self.doc_editor_offset)

        # Redo the effect of scaling:
        output_painter.scale(1.0 / scale_ratio, 1.0 / scale_ratio)

        # Go to the original reference frame:
        output_painter.translate(-rect.left(), -rect.top())

        return actual_scale_ratio

    # FIXME FIXME factor-out the common code between these two methods!

    def drawTableOfContentsPageToRect(self, lines, painter, rect):
        """
        Draws the given table of contents page to the specified rect.
        <lines> is a list of (song_name, song_num) tuples for this page.
        """

        # Go to songs's reference frame:
        painter.translate(rect.left(), rect.top())

        max_width = rect.width()
        max_height = rect.height()
        max_name_width = max_width - self.lyrics_font_metrics.boundingRect(".999").width()

        lyrics_height = self.lyrics_font_metrics.height()
        dot_char_width = self.lyrics_font_metrics.boundingRect(".").width()

        curr_height = 0.0
        for song_name, song_num in lines:
            # Keep removing the last word of the song title until it fits into a line:
            while self.lyrics_font_metrics.boundingRect(song_name).width() > max_name_width:
                # Remove the last word:
                s = song_name.split()
                if len(s) == 1:
                    # Only left with one word
                    break
                # If there IS something to remove
                remove_chars = len(s[-1]) + 1
                song_name = song_name[:-remove_chars]

            rect = QtCore.QRect(0, int(curr_height), int(max_width), int(lyrics_height))
            name_bounds_rect = painter.drawText(rect, Qt.AlignmentFlag.AlignLeft,
                                                song_name)
            num_bounds_rect = painter.drawText(rect, Qt.AlignmentFlag.AlignRight,
                                               str(song_num))

            dots_left = name_bounds_rect.right()
            dots_right = num_bounds_rect.left()
            dots_width = dots_right - dots_left

            num_dots = int(dots_width // dot_char_width)

            if num_dots >= 3:
                dots_str = '.' * (num_dots - 2)
                dots_str = ' ' + dots_str + ' '

                # FIXME display dots a bit higher
                rect = QtCore.QRect(int(dots_left), int(curr_height), int(dots_width), int(lyrics_height))
                painter.drawText(rect, Qt.AlignmentFlag.AlignLeft, dots_str)

            curr_height += lyrics_height

        # Go to the original reference frame:
        painter.translate(-rect.left(), -rect.top())
