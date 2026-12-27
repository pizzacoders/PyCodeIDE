import os
import subprocess
import sys

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QAction, QApplication, QDialog, QFileDialog, QFrame, QHBoxLayout,
    QInputDialog, QLabel, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QStatusBar,
    QTabWidget, QVBoxLayout, QWidget
)

from editor import CodeEditor
from interface import InterfaceGenerator


class WelcomeWindow(QDialog):
    def __init__(self, interface_manager):
        super().__init__()
        self.interface_manager = interface_manager
        self.selected_path = None
        self.setWindowTitle("PyCode IDE - Welcome")
        self.setFixedSize(780, 500)
        self._init_ui()
        t = self.interface_manager.load_theme()
        self.setStyleSheet(self.interface_manager.get_stylesheet(t))

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 30)
        root.setSpacing(20)

        # Header
        title = QLabel("PyCode IDE")
        title.setStyleSheet("font-size: 28px; font-weight: bold;")
        subtitle = QLabel("Lightweight Python Editor with IntelliSense & Syntax Highlighting")
        subtitle.setStyleSheet("font-size: 13px; opacity: 0.75;")
        root.addWidget(title)
        root.addWidget(subtitle)

        # Two-column body
        columns = QHBoxLayout()
        columns.setSpacing(30)

        # Left column: Start + Recent
        left = QVBoxLayout()
        left.setSpacing(10)

        start_lbl = QLabel("Start")
        start_lbl.setStyleSheet("font-size: 15px; font-weight: bold; margin-top: 6px;")
        left.addWidget(start_lbl)

        self.btn_create = QPushButton("➕  New Project...")
        self.btn_open = QPushButton("📂  Open Folder...")
        self.btn_create.setCursor(Qt.PointingHandCursor)
        self.btn_open.setCursor(Qt.PointingHandCursor)
        self.btn_create.clicked.connect(self.handle_create)
        self.btn_open.clicked.connect(self.handle_open)
        left.addWidget(self.btn_create)
        left.addWidget(self.btn_open)

        recent_lbl = QLabel("Recent")
        recent_lbl.setStyleSheet("font-size: 15px; font-weight: bold; margin-top: 14px;")
        left.addWidget(recent_lbl)

        self.recent_list = QListWidget()
        self.recent_list.setCursor(Qt.PointingHandCursor)
        recent_projects = self.interface_manager.load_recent_projects()
        if recent_projects:
            for path in recent_projects:
                item = QListWidgetItem(f"{os.path.basename(path)}   —   {path}")
                item.setData(Qt.UserRole, path)
                self.recent_list.addItem(item)
        else:
            empty_item = QListWidgetItem("No recent projects yet")
            empty_item.setFlags(Qt.NoItemFlags)
            self.recent_list.addItem(empty_item)

        self.recent_list.itemDoubleClicked.connect(self.handle_recent_click)
        self.recent_list.itemClicked.connect(self.handle_recent_click)
        left.addWidget(self.recent_list)

        # Divider
        divider = QFrame()
        divider.setFrameShape(QFrame.VLine)
        divider.setStyleSheet("opacity: 0.2;")

        # Right column: Walkthroughs & Shortcuts
        right = QVBoxLayout()
        right.setSpacing(10)

        tips_lbl = QLabel("Shortcuts & IntelliSense")
        tips_lbl.setStyleSheet("font-size: 15px; font-weight: bold; margin-top: 6px;")
        right.addWidget(tips_lbl)

        tips = [
            ("Tab", "Accept autocomplete suggestion or indent 4 spaces"),
            ("Shift + Tab", "Unindent selected lines"),
            ("Ctrl + Space", "Trigger code & import suggestions"),
            ("Ctrl + /", "Toggle line comment (#)"),
            ("Ctrl + S", "Save current file"),
            ("F5", "Run current Python file"),
        ]
        for key, desc in tips:
            card = QLabel(f"<b>{key}</b><br><span style='opacity:0.8'>{desc}</span>")
            card.setWordWrap(True)
            card.setStyleSheet("padding: 8px 10px; border-radius: 6px; background-color: rgba(255,255,255,0.05);")
            right.addWidget(card)

        right.addStretch(1)

        columns.addLayout(left, 3)
        columns.addWidget(divider)
        columns.addLayout(right, 2)
        root.addLayout(columns)

    def handle_create(self):
        parent_dir = QFileDialog.getExistingDirectory(self, "Select Location for Project")
        if parent_dir:
            name, ok = QInputDialog.getText(self, "Project Name", "Enter folder name:")
            if ok and name:
                project_path = os.path.join(parent_dir, name)
                try:
                    os.makedirs(project_path, exist_ok=True)
                    self.accept_with_path(project_path)
                except Exception as e:
                    QMessageBox.critical(self, "Error", f"Failed to create: {e}")

    def handle_open(self):
        path = QFileDialog.getExistingDirectory(self, "Select Project Folder")
        if path:
            self.accept_with_path(path)

    def handle_recent_click(self, item):
        path = item.data(Qt.UserRole)
        if path and os.path.isdir(path):
            self.accept_with_path(path)

    def accept_with_path(self, path):
        self.interface_manager.add_recent_project(path)
        self.selected_path = path
        self.accept()


class CodeEditorApp(QMainWindow):
    def __init__(self, project_path, interface_manager):
        super().__init__()
        self.project_path = project_path
        self.interface_manager = interface_manager
        self.open_files = {}

        self.setWindowTitle(f"PyCode IDE - {os.path.basename(project_path)}")
        self.setGeometry(100, 100, 1300, 850)

        self._init_ui()
        self._init_menu()
        self.refresh_file_list()
        self.apply_theme_from_config()

    def _init_ui(self):
        central_widget = QWidget()
        self.main_layout = QHBoxLayout(central_widget)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        self.sidebar = QWidget()
        self.sidebar.setFixedWidth(260)
        sidebar_layout = QVBoxLayout(self.sidebar)

        self.file_list = QListWidget()
        self.file_list.itemDoubleClicked.connect(self.open_file)

        self.btn_new_file = QPushButton("New File")
        self.btn_new_file.clicked.connect(self.create_new_file)

        self.btn_delete_file = QPushButton("Delete File")
        self.btn_delete_file.clicked.connect(self.delete_selected_file)

        sidebar_layout.addWidget(QLabel("EXPLORER"))
        sidebar_layout.addWidget(self.file_list)
        sidebar_layout.addWidget(self.btn_new_file)
        sidebar_layout.addWidget(self.btn_delete_file)

        # Editor + Output Splitter
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._update_cursor_status)

        self.output_panel = QPlainTextEdit()
        self.output_panel.setReadOnly(True)
        self.output_panel.setPlaceholderText("Run output will appear here (F5)...")
        self.output_panel.setMaximumHeight(200)
        self.output_panel.hide()

        splitter = QSplitter(Qt.Vertical)
        splitter.addWidget(self.tabs)
        splitter.addWidget(self.output_panel)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)

        bottom_layout = QHBoxLayout()
        self.run_button = QPushButton("▶ Run (F5)")
        self.run_button.clicked.connect(self.run_current_file)
        self.settings_button = QPushButton("Randomize Theme")
        self.settings_button.clicked.connect(self.regenerate_theme)
        bottom_layout.addWidget(self.run_button)
        bottom_layout.addWidget(self.settings_button)
        bottom_layout.addStretch(1)

        editor_container = QWidget()
        editor_layout = QVBoxLayout(editor_container)
        editor_layout.addWidget(splitter)
        editor_layout.addLayout(bottom_layout)

        self.main_layout.addWidget(self.sidebar)
        self.main_layout.addWidget(editor_container)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.cursor_label = QLabel("Ln 1, Col 1  |  Python  |  Spaces: 4  |  UTF-8")
        self.status_bar.addPermanentWidget(self.cursor_label)
        self.status_bar.showMessage("Ready")

        self.setCentralWidget(central_widget)

    def _init_menu(self):
        menubar = self.menuBar()
        file_menu = menubar.addMenu("File")

        self.save_action = QAction("Save Current", self)
        self.save_action.setShortcut("Ctrl+S")
        self.save_action.triggered.connect(self.save_current_file)

        self.save_all_action = QAction("Save All", self)
        self.save_all_action.setShortcut("Ctrl+Shift+S")
        self.save_all_action.triggered.connect(self.save_all_files)

        file_menu.addAction(self.save_action)
        file_menu.addAction(self.save_all_action)

        run_menu = menubar.addMenu("Run")
        self.run_action = QAction("Run Python File", self)
        self.run_action.setShortcut("F5")
        self.run_action.triggered.connect(self.run_current_file)
        run_menu.addAction(self.run_action)

    def refresh_file_list(self):
        self.file_list.clear()
        try:
            for file in sorted(os.listdir(self.project_path)):
                if file.endswith((".py", ".txt", ".md")):
                    self.file_list.addItem(file)
        except Exception as e:
            self.status_bar.showMessage(f"Error loading files: {e}")

    def create_new_file(self):
        name, ok = QInputDialog.getText(self, "New File", "Enter filename (e.g. main.py):")
        if ok and name:
            if not name.endswith(".py"):
                name += ".py"
            full_path = os.path.join(self.project_path, name)
            try:
                with open(full_path, 'w', encoding='utf-8') as f:
                    f.write("")
                self.refresh_file_list()
                self.open_file_by_path(full_path)
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Could not create file: {e}")

    def delete_selected_file(self):
        selected_item = self.file_list.currentItem()
        if not selected_item:
            QMessageBox.warning(self, "Warning", "Please select a file to delete!")
            return

        filename = selected_item.text()
        full_path = os.path.join(self.project_path, filename)

        reply = QMessageBox.question(
            self, "Confirm Delete",
            f"Are you sure you want to delete {filename}?\nThis cannot be undone!",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            try:
                if full_path in self.open_files:
                    editor_widget = self.open_files[full_path]
                    index = self.tabs.indexOf(editor_widget)
                    if index != -1:
                        self.tabs.removeTab(index)
                    del self.open_files[full_path]

                os.remove(full_path)
                self.refresh_file_list()
                self.status_bar.showMessage(f"Deleted: {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Could not delete file: {e}")

    def open_file(self, item):
        full_path = os.path.join(self.project_path, item.text())
        self.open_file_by_path(full_path)

    def open_file_by_path(self, path):
        if path in self.open_files:
            self.tabs.setCurrentWidget(self.open_files[path])
            return

        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()

            editor = CodeEditor(project_path=self.project_path)
            editor.setPlainText(content)
            editor.cursorPositionChanged.connect(self._update_cursor_status)

            filename = os.path.basename(path)
            index = self.tabs.addTab(editor, filename)
            self.tabs.setCurrentIndex(index)
            self.open_files[path] = editor
            self.status_bar.showMessage(f"Opened: {path}")
            self._update_cursor_status()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not open: {e}")

    def _update_cursor_status(self):
        editor = self.tabs.currentWidget()
        if isinstance(editor, CodeEditor):
            tc = editor.textCursor()
            ln = tc.blockNumber() + 1
            col = tc.positionInBlock() + 1
            self.cursor_label.setText(f"Ln {ln}, Col {col}  |  Python  |  Spaces: 4  |  UTF-8")

    def close_tab(self, index):
        widget = self.tabs.widget(index)
        for path, editor in list(self.open_files.items()):
            if editor == widget:
                del self.open_files[path]
                break
        self.tabs.removeTab(index)

    def save_current_file(self):
        current_widget = self.tabs.currentWidget()
        if not current_widget:
            return None

        for path, editor in self.open_files.items():
            if editor == current_widget:
                try:
                    with open(path, 'w', encoding='utf-8') as f:
                        f.write(editor.toPlainText())
                    self.status_bar.showMessage(f"Saved: {path}")
                    return path
                except Exception as e:
                    QMessageBox.critical(self, "Error", f"Save failed: {e}")
                    return None
        return None

    def save_all_files(self):
        try:
            for path, editor in self.open_files.items():
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(editor.toPlainText())
            self.status_bar.showMessage("All files saved successfully.")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Save all failed: {e}")

    def run_current_file(self):
        path = self.save_current_file()
        if not path or not path.endswith(".py"):
            self.status_bar.showMessage("Open a .py file to run.")
            return
        self.output_panel.show()
        self.output_panel.setPlainText(f"$ python3 {os.path.basename(path)}\n")
        try:
            result = subprocess.run(
                [sys.executable, path],
                cwd=self.project_path,
                capture_output=True,
                text=True,
                timeout=15
            )
            out = (result.stdout or "") + (result.stderr or "")
            self.output_panel.appendPlainText(out or "(Process exited with no output)")
            self.status_bar.showMessage(f"Finished with exit code {result.returncode}")
        except subprocess.TimeoutExpired:
            self.output_panel.appendPlainText("\n[Timed out after 15s]")
        except Exception as e:
            self.output_panel.appendPlainText(f"\n[Error: {e}]")

    def apply_theme_from_config(self):
        t = self.interface_manager.load_theme()
        self.interface_manager.app.setStyleSheet(self.interface_manager.get_stylesheet(t))

    def regenerate_theme(self):
        t = self.interface_manager.generate_random_theme()
        self.interface_manager.app.setStyleSheet(self.interface_manager.get_stylesheet(t))


if __name__ == '__main__':
    app = QApplication(sys.argv)
    gen = InterfaceGenerator(app)

    welcome = WelcomeWindow(gen)
    if welcome.exec_() == QDialog.Accepted:
        editor = CodeEditorApp(welcome.selected_path, gen)
        editor.show()
        sys.exit(app.exec_())
    else:
        sys.exit(0)
