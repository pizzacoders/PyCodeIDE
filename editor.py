import ast
import builtins
import importlib
import keyword
import os
import pkgutil
import re
import sys

from PyQt5.QtCore import Qt, QRect, QSize, QStringListModel
from PyQt5.QtGui import (
    QColor, QFont, QPainter, QSyntaxHighlighter, QTextCharFormat, QTextCursor
)
from PyQt5.QtWidgets import QCompleter, QPlainTextEdit, QTextEdit, QWidget


def _collect_installed_modules():
    """Collect built-in and installed top-level Python module names."""
    modules = set(sys.builtin_module_names)
    try:
        for _, name, _ in pkgutil.iter_modules():
            if not name.startswith("_"):
                modules.add(name)
    except Exception:
        pass
    return sorted(modules)


_CACHED_MODULES = None


def get_installed_modules():
    global _CACHED_MODULES
    if _CACHED_MODULES is None:
        _CACHED_MODULES = _collect_installed_modules()
    return _CACHED_MODULES


class PythonHighlighter(QSyntaxHighlighter):
    """VS Code-inspired Python syntax highlighter."""

    KEYWORDS = set(keyword.kwlist)
    BUILTINS = set(dir(builtins)) | {"self", "cls"}

    def __init__(self, document):
        super().__init__(document)
        self.rules = []

        # Formats
        kw_fmt = QTextCharFormat()
        kw_fmt.setForeground(QColor("#c678dd"))  # Purple
        kw_fmt.setFontWeight(QFont.Bold)

        builtin_fmt = QTextCharFormat()
        builtin_fmt.setForeground(QColor("#56b6c2"))  # Cyan

        def_class_fmt = QTextCharFormat()
        def_class_fmt.setForeground(QColor("#61afef"))  # Blue
        def_class_fmt.setFontWeight(QFont.Bold)

        decorator_fmt = QTextCharFormat()
        decorator_fmt.setForeground(QColor("#e5c07b"))  # Yellow

        number_fmt = QTextCharFormat()
        number_fmt.setForeground(QColor("#d19a66"))  # Orange

        string_fmt = QTextCharFormat()
        string_fmt.setForeground(QColor("#98c379"))  # Green

        comment_fmt = QTextCharFormat()
        comment_fmt.setForeground(QColor("#5c6370"))  # Gray
        comment_fmt.setFontItalic(True)

        self.string_fmt = string_fmt

        # Keywords
        kw_pattern = r"\b(" + "|".join(sorted(self.KEYWORDS)) + r")\b"
        self.rules.append((re.compile(kw_pattern), kw_fmt, 0))

        # Builtins
        builtin_pattern = r"\b(" + "|".join(sorted(self.BUILTINS)) + r")\b"
        self.rules.append((re.compile(builtin_pattern), builtin_fmt, 0))

        # def / class names
        self.rules.append((re.compile(r"\bdef\s+([A-Za-z_]\w*)"), def_class_fmt, 1))
        self.rules.append((re.compile(r"\bclass\s+([A-Za-z_]\w*)"), def_class_fmt, 1))

        # Decorators
        self.rules.append((re.compile(r"@[A-Za-z_][\w.]*"), decorator_fmt, 0))

        # Numbers
        self.rules.append((re.compile(r"\b(0[xXoObB][0-9a-fA-F_]+|\d+(\.\d+)?([eE][+-]?\d+)?)\b"), number_fmt, 0))

        # Single-line strings (f/r/b/u prefixes supported)
        self.rules.append((re.compile(r"[fFrRbBuU]{0,2}'[^'\\]*(\\.[^'\\]*)*'"), string_fmt, 0))
        self.rules.append((re.compile(r'[fFrRbBuU]{0,2}"[^"\\]*(\\.[^"\\]*)*"'), string_fmt, 0))

        # Comments
        self.rules.append((re.compile(r"#[^\n]*"), comment_fmt, 0))

        # Multiline string delimiters
        self.tri_single = re.compile(r"'''")
        self.tri_double = re.compile(r'"""')

    def highlightBlock(self, text):
        for pattern, fmt, group in self.rules:
            for match in pattern.finditer(text):
                start, end = match.span(group)
                self.setFormat(start, end - start, fmt)

        self.setCurrentBlockState(0)
        in_multiline = self._match_multiline(text, self.tri_single, 1)
        if not in_multiline:
            self._match_multiline(text, self.tri_double, 2)

    def _match_multiline(self, text, delimiter, state_id):
        if self.previousBlockState() == state_id:
            start = 0
            add = 0
        else:
            match = delimiter.search(text)
            if not match:
                return False
            start = match.start()
            add = match.end() - match.start()

        while start >= 0:
            end_match = delimiter.search(text, start + add)
            if end_match:
                length = end_match.end() - start
                self.setCurrentBlockState(0)
                self.setFormat(start, length, self.string_fmt)
                next_match = delimiter.search(text, start + length)
                start = next_match.start() if next_match else -1
                add = (next_match.end() - next_match.start()) if next_match else 0
            else:
                self.setCurrentBlockState(state_id)
                self.setFormat(start, len(text) - start, self.string_fmt)
                return True
        return False


class LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.code_editor = editor

    def sizeHint(self):
        return QSize(self.code_editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self.code_editor.line_number_area_paint_event(event)


class CodeEditor(QPlainTextEdit):
    """VS Code-like Python editor with line numbers, smart Tab, auto-indent, and IntelliSense."""

    PAIRS = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}
    SNIPPETS = {
        "ifmain": 'if __name__ == "__main__":\n    ',
        "def": "def name(args):\n    ",
        "class": "class Name:\n    def __init__(self):\n        ",
        "try": "try:\n    \nexcept Exception as e:\n    ",
    }

    def __init__(self, project_path=None, parent=None):
        super().__init__(parent)
        self.project_path = project_path
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)

        self.highlighter = PythonHighlighter(self.document())
        self.line_number_area = LineNumberArea(self)

        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        self.cursorPositionChanged.connect(self.highlight_current_line)

        self.update_line_number_area_width(0)
        self.highlight_current_line()

        # Autocomplete setup
        self.completer = QCompleter(self)
        self.completer.setWidget(self)
        self.completer.setCompletionMode(QCompleter.PopupCompletion)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.activated.connect(self.insert_completion)
        self._completer_model = QStringListModel(self)
        self.completer.setModel(self._completer_model)

    # --- Line Number Area ---
    def line_number_area_width(self):
        digits = len(str(max(1, self.blockCount())))
        return 16 + self.fontMetrics().horizontalAdvance("9") * digits

    def update_line_number_area_width(self, _):
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def update_line_number_area(self, rect, dy):
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_line_number_area_width(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_number_area.setGeometry(QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height()))

    def line_number_area_paint_event(self, event):
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QColor(0, 0, 0, 25))

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())

        current_block = self.textCursor().blockNumber()
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(block_number + 1)
                painter.setPen(QColor("#abb2bf") if block_number == current_block else QColor("#5c6370"))
                painter.drawText(
                    0, top, self.line_number_area.width() - 6,
                    self.fontMetrics().height(), Qt.AlignRight, number
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    def highlight_current_line(self):
        extra_selections = []
        if not self.isReadOnly():
            selection = QTextEdit.ExtraSelection()
            selection.format.setBackground(QColor(255, 255, 255, 14))
            selection.format.setProperty(QTextCharFormat.FullWidthSelection, True)
            selection.cursor = self.textCursor()
            selection.cursor.clearSelection()
            extra_selections.append(selection)
        self.setExtraSelections(extra_selections)

    # --- Autocomplete & IntelliSense ---
    def _get_local_modules(self):
        if not self.project_path or not os.path.isdir(self.project_path):
            return []
        mods = []
        try:
            for f in os.listdir(self.project_path):
                if f.endswith(".py") and f != "__init__.py":
                    mods.append(f[:-3])
        except Exception:
            pass
        return mods

    def _get_file_symbols(self):
        text = self.toPlainText()
        symbols = set()
        try:
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    symbols.add(node.name)
                elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                    symbols.add(node.id)
                elif isinstance(node, ast.alias):
                    symbols.add(node.asname or node.name.split(".")[0])
        except SyntaxError:
            for m in re.finditer(r"\b(?:def|class)\s+([A-Za-z_]\w*)", text):
                symbols.add(m.group(1))
            for m in re.finditer(r"^([A-Za-z_]\w*)\s*=", text, re.MULTILINE):
                symbols.add(m.group(1))
        return symbols

    def _build_completions(self, line_before_cursor):
        # 1. `from <mod> import <prefix>`
        from_match = re.match(r"^\s*from\s+([A-Za-z_][\w.]*)\s+import\s+([A-Za-z_0-9]*)$", line_before_cursor)
        if from_match:
            mod_name = from_match.group(1)
            try:
                mod = importlib.import_module(mod_name)
                return sorted(a for a in dir(mod) if not a.startswith("_"))
            except Exception:
                return []

        # 2. `import <prefix>` or `from <prefix>`
        if re.match(r"^\s*(import|from)\s+[A-Za-z_0-9.]*$", line_before_cursor):
            return sorted(set(get_installed_modules()) | set(self._get_local_modules()))

        # 3. Attribute access `<obj>.<prefix>`
        attr_match = re.search(r"([A-Za-z_]\w*)\.[A-Za-z_0-9]*$", line_before_cursor)
        if attr_match:
            obj_name = attr_match.group(1)
            try:
                mod = importlib.import_module(obj_name)
                return sorted(a for a in dir(mod) if not a.startswith("_"))
            except Exception:
                pass

        # 4. General Python completions: keywords, builtins, file symbols, snippets
        words = (
            set(keyword.kwlist)
            | set(dir(builtins))
            | self._get_file_symbols()
            | set(self.SNIPPETS.keys())
        )
        return sorted(w for w in words if not w.startswith("__"))

    def _text_under_cursor(self):
        tc = self.textCursor()
        tc.select(QTextCursor.WordUnderCursor)
        return tc.selectedText()

    def insert_completion(self, completion):
        tc = self.textCursor()
        prefix = self.completer.completionPrefix()
        if prefix:
            tc.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, len(prefix))
        text_to_insert = self.SNIPPETS.get(completion, completion)
        tc.insertText(text_to_insert)
        self.setTextCursor(tc)

    def _show_completions(self, force=False):
        tc = self.textCursor()
        block_text = tc.block().text()[:tc.positionInBlock()]
        prefix = self._text_under_cursor()
        if not prefix.replace("_", "").isalnum():
            prefix = ""

        in_import = bool(re.match(r"^\s*(import|from)\s+", block_text))
        in_attr = block_text.endswith(".") or bool(re.search(r"[A-Za-z_]\w*\.[A-Za-z_0-9]*$", block_text))

        if not force and not in_import and not in_attr and len(prefix) < 2:
            self.completer.popup().hide()
            return

        suggestions = self._build_completions(block_text)
        if not suggestions:
            self.completer.popup().hide()
            return

        self._completer_model.setStringList(suggestions)
        self.completer.setCompletionPrefix(prefix)

        if self.completer.completionCount() == 0:
            self.completer.popup().hide()
            return

        cr = self.cursorRect()
        cr.setWidth(
            self.completer.popup().sizeHintForColumn(0)
            + self.completer.popup().verticalScrollBar().sizeHint().width()
            + 20
        )
        self.completer.complete(cr)

    # --- Key Handling (Tab, Shift+Tab, Enter, Auto-pairs, Ctrl+/) ---
    def keyPressEvent(self, event):
        popup = self.completer.popup()
        if popup.isVisible():
            if event.key() in (Qt.Key_Tab, Qt.Key_Enter, Qt.Key_Return):
                index = popup.currentIndex()
                if not index.isValid():
                    index = self.completer.completionModel().index(0, 0)
                if index.isValid():
                    self.insert_completion(index.data())
                    popup.hide()
                    return
            elif event.key() == Qt.Key_Escape:
                popup.hide()
                return

        # Ctrl+Space: force autocomplete
        if event.key() == Qt.Key_Space and (event.modifiers() & Qt.ControlModifier):
            self._show_completions(force=True)
            return

        # Ctrl+/ : toggle comment
        if event.key() == Qt.Key_Slash and (event.modifiers() & Qt.ControlModifier):
            self._toggle_comment()
            return

        # Tab / Backtab (Shift+Tab)
        if event.key() == Qt.Key_Tab and not (event.modifiers() & Qt.ControlModifier):
            if self.textCursor().hasSelection():
                self._indent_selection(unindent=False)
            else:
                self.insertPlainText("    ")
            return

        if event.key() == Qt.Key_Backtab:
            self._indent_selection(unindent=True)
            return

        # Enter / Return: auto-indent
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            tc = self.textCursor()
            line = tc.block().text()[:tc.positionInBlock()]
            indent = re.match(r"^(\s*)", line).group(1)
            if line.rstrip().endswith(":"):
                indent += "    "
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            return

        # Auto-closing pairs
        char = event.text()
        if char in self.PAIRS and not self.textCursor().hasSelection():
            tc = self.textCursor()
            next_char = tc.block().text()[tc.positionInBlock():tc.positionInBlock() + 1]
            if char in ('"', "'") and next_char == char:
                tc.movePosition(QTextCursor.Right)
                self.setTextCursor(tc)
                return
            super().keyPressEvent(event)
            self.insertPlainText(self.PAIRS[char])
            tc = self.textCursor()
            tc.movePosition(QTextCursor.Left)
            self.setTextCursor(tc)
            return

        if char in (")", "]", "}"):
            tc = self.textCursor()
            next_char = tc.block().text()[tc.positionInBlock():tc.positionInBlock() + 1]
            if next_char == char:
                tc.movePosition(QTextCursor.Right)
                self.setTextCursor(tc)
                return

        super().keyPressEvent(event)

        if char and (char.isalnum() or char in ("_", ".", " ")):
            self._show_completions(force=False)
        elif event.key() == Qt.Key_Backspace:
            self._show_completions(force=False)

    def _indent_selection(self, unindent=False):
        tc = self.textCursor()
        start = tc.selectionStart()
        end = tc.selectionEnd()
        tc.setPosition(start)
        start_block = tc.blockNumber()
        tc.setPosition(end)
        end_block = tc.blockNumber()

        tc.beginEditBlock()
        for block_num in range(start_block, end_block + 1):
            block = self.document().findBlockByNumber(block_num)
            cur = QTextCursor(block)
            if unindent:
                text = block.text()
                spaces = len(text) - len(text.lstrip(" "))
                remove = min(4, spaces)
                if remove > 0:
                    cur.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, remove)
                    cur.removeSelectedText()
            else:
                cur.insertText("    ")
        tc.endEditBlock()

    def _toggle_comment(self):
        tc = self.textCursor()
        start = tc.selectionStart()
        end = tc.selectionEnd()
        tc.setPosition(start)
        start_block = tc.blockNumber()
        tc.setPosition(end)
        end_block = tc.blockNumber()

        tc.beginEditBlock()
        for block_num in range(start_block, end_block + 1):
            block = self.document().findBlockByNumber(block_num)
            text = block.text()
            cur = QTextCursor(block)
            stripped = text.lstrip(" ")
            indent = len(text) - len(stripped)
            if stripped.startswith("# "):
                cur.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, indent)
                cur.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 2)
                cur.removeSelectedText()
            elif stripped.startswith("#"):
                cur.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, indent)
                cur.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1)
                cur.removeSelectedText()
            else:
                cur.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, indent)
                cur.insertText("# ")
        tc.endEditBlock()
