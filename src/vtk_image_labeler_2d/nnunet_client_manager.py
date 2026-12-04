import json
from PyQt5.QtCore import Qt, pyqtSignal, QObject, QTimer
from PyQt5.QtWidgets import (QVBoxLayout, QPushButton, QLabel, QWidget, 
                             QDockWidget, QHBoxLayout, QLineEdit, QComboBox, 
                             QTextEdit, QSizePolicy, QDialog, QListWidget, QListWidgetItem,
                             QToolButton)

from PyQt5.QtWidgets import QTabWidget
from PyQt5.QtWidgets import QVBoxLayout, QPushButton, QTextEdit, QHBoxLayout, QDialog, QMessageBox

from logger import logger
from color_rotator import ColorRotator
import nnunet_service
import qt_tools 
import requests

from config import get_config, get_nnunet_server_url, get_nnunet_server_urls, set_nnunet_selected_server_url
conf = get_config()



def extract_image_number(filename):
    import re
    match = re.match(r'^.*?_(\d+)_\d+\.(nii\.gz|mha|mhd)$', filename)
    if match:
        return int(match.group(1))
    raise ValueError(f"Could not extract number from filename: {filename}")

class NewDatasetDialog(QDialog):
    """Popup window for creating a new dataset."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New Dataset")
        self.setGeometry(300, 200, 500, 400)  # Set window size
        qt_tools.persist_widget_geometry(self, "new_dataset")

        # Layout
        layout = QVBoxLayout()

        # Edit box with default JSON
        self.text_edit = QTextEdit()
        self.text_edit.setText(self.get_default_json())  # Load default JSON
        layout.addWidget(self.text_edit)

        # Button layout
        button_layout = QHBoxLayout()

        # Create Button
        self.create_button = QPushButton("Create")
        self.create_button.clicked.connect(self.create_dataset)
        button_layout.addWidget(self.create_button)

        # Cancel Button
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)  # Close window
        button_layout.addWidget(self.cancel_button)

        layout.addLayout(button_layout)
        self.setLayout(layout)

    def get_default_json(self):
        """Returns a default JSON structure as a formatted string."""
        default_data = {
            "name": "NewName",
            "description": "New description",
            "reference": "Your institution",
            "licence": "CC-BY-SA 4.0",
            "tensorImageSize": "2D",
            "labels": {
                "background": 0,
                "label1": 1
            },
            "channel_names": {
                "0": "image"
            }
        }
        return json.dumps(default_data, indent=4)  # Return formatted JSON

    def show_error_popup(self, message):
        """Display an error message popup."""
        QMessageBox.critical(self, "Error", message, QMessageBox.Ok)

    def create_dataset(self):
        """Handles the 'Create' button click with validation checks."""
        try:
            dataset_data = json.loads(self.text_edit.toPlainText())  # Parse JSON

            # **Validation 1: Check if all required fields exist**
            required_fields = ["name", "description", "reference", "licence", "tensorImageSize", "labels", "channel_names"]
            for field in required_fields:
                if field not in dataset_data:
                    self.show_error_popup(f"⚠ Error: Missing required field '{field}'.")
                    return

            # **Validation 2: Check if "name" is alphanumeric without spaces**
            if not dataset_data["name"].isalnum():
                self.show_error_popup("⚠ Error: 'name' must be alphanumeric and contain no spaces.")
                return

            # This app only creates 2D datasets.
            if str(dataset_data.get("tensorImageSize", "")).upper() != "2D":
                self.show_error_popup("⚠ Error: 'tensorImageSize' must be '2D'.")
                return
            dataset_data["tensorImageSize"] = "2D"

            # **Validation 4: Ensure "labels" contains "background" with value 0**
            if "background" not in dataset_data["labels"] or dataset_data["labels"]["background"] != 0:
                self.show_error_popup("⚠ Error: 'labels' must include a 'background' key with value 0.")
                return

            # If all validations pass, store the dataset and close the window
            self.new_dataset = dataset_data  # Store the new dataset
            self.accept()  # Close window after successful creation

        except json.JSONDecodeError:
            self.show_error_popup("⚠ Error: Invalid JSON format! Please fix it.")  # Show error

class FileContentDialog(QDialog):
    """Popup window for displaying file content."""
    
    def __init__(self, file_name, content, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"File Content: {file_name}")
        self.setGeometry(300, 200, 800, 600)  # Set window size
        qt_tools.persist_widget_geometry(self, "file_content")
        
        # Layout
        layout = QVBoxLayout()
        
        # File name label
        name_label = QLabel(f"File: {file_name}")
        name_label.setStyleSheet("font-weight: bold; font-size: 12pt;")
        layout.addWidget(name_label)
        
        # Content text area
        self.text_edit = QTextEdit()
        self.text_edit.setReadOnly(True)
        self.text_edit.setFontFamily("Courier")
        
        # Format content based on type
        if isinstance(content, (dict, list)):
            # JSON content - prettify it
            formatted_content = json.dumps(content, indent=4)
        elif isinstance(content, str):
            formatted_content = content
        else:
            formatted_content = str(content)
        
        self.text_edit.setPlainText(formatted_content)
        layout.addWidget(self.text_edit)
        
        # Close button
        button_layout = QHBoxLayout()
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        button_layout.addWidget(close_button)
        layout.addLayout(button_layout)
        
        self.setLayout(layout)

class CollapsibleGroupBox(QWidget):
    """A collapsible widget with a title bar that can expand/collapse its content."""
    
    # Class-level list to track all instances for accordion behavior
    _all_instances = []
    
    def __init__(self, title="", parent=None, start_expanded=False):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        
        # Add this instance to the list
        CollapsibleGroupBox._all_instances.append(self)
        
        # Toggle button (acts as title bar)
        self.toggle_button = QPushButton(title)
        self.toggle_button.setCheckable(True)
        self.toggle_button.setChecked(start_expanded)  # Use parameter instead of always True
        self.toggle_button.setStyleSheet("""
            QPushButton {
                text-align: left;
                font-weight: bold;
                border: 1px solid #ccc;
                padding: 5px;
                background-color: #f0f0f0;
            }
            QPushButton::checked {
                background-color: #e0e0e0;
            }
            QPushButton:hover {
                background-color: #d0d0d0;
            }
        """)
        self.toggle_button.clicked.connect(self.toggle)
        
        # Content widget
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout()
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_widget.setLayout(self.content_layout)
        
        # Main layout
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addWidget(self.toggle_button)
        main_layout.addWidget(self.content_widget)
        self.setLayout(main_layout)
        
        # Set initial visibility based on start_expanded
        self.content_widget.setVisible(start_expanded)
        
        # Update button text with arrow indicator
        self._update_button_text()
    
    def toggle(self, checked):
        """Toggle the visibility of the content widget. If expanding, collapse others."""
        if checked:
            # Collapse all other instances
            for instance in CollapsibleGroupBox._all_instances:
                if instance != self and instance.toggle_button.isChecked():
                    instance.toggle_button.setChecked(False)
                    instance.content_widget.setVisible(False)
                    instance._update_button_text()
        
        self.content_widget.setVisible(checked)
        self._update_button_text()
    
    def _update_button_text(self):
        """Update the button text with arrow indicator."""
        arrow = "▼" if self.toggle_button.isChecked() else "▶"
        title = self.toggle_button.text().replace("▼", "").replace("▶", "").strip()
        self.toggle_button.setText(f"{arrow} {title}")
    
    def setTitle(self, title):
        """Set the title of the collapsible panel."""
        arrow = "▼" if self.toggle_button.isChecked() else "▶"
        self.toggle_button.setText(f"{arrow} {title}")
    
    def addWidget(self, widget):
        """Add a widget to the content area."""
        self.content_layout.addWidget(widget)
    
    def addLayout(self, layout):
        """Add a layout to the content area."""
        self.content_layout.addLayout(layout)

from base_object import BaseObject
class nnUNetDatasetManager(BaseObject):
    """Main application class for dataset management."""

    log_message = pyqtSignal(str, str)  # For emitting log messages
    image_dataset_downloaded = pyqtSignal(str, str, QObject) # 
    label_dataset_downloaded = pyqtSignal(str, QObject)

    def __init__(self, segmentation_list_manager, name):
        super().__init__()
        self.name = name
        self.segmentation_list_manager = segmentation_list_manager
        self.color_rotator = ColorRotator()
        self.datasets = []  # Ensure datasets list is initialized

    def setup_ui(self):
        """Set up the UI with a dockable widget."""
        dock = QDockWidget(self.name)
        dock.setObjectName("nnUNetDashboardDock")
        widget = QWidget()
        layout = QVBoxLayout()

        self.main_widget = widget

        # connection layout
        layout.addLayout(self._create_connection_layout())

        # dataset layout
        layout.addLayout(self._create_dataset_layout())

        # Button layout
        layout.addLayout(self._create_command_button_layout())

        widget.setLayout(layout)
        dock.setWidget(widget)

        self.dock_widget = dock
        return None, dock

    def _create_connection_layout(self):
        import flowlayout
        from PyQt5.QtWidgets import QSizePolicy

        # Wrap URL / Connect / Ping / status onto extra lines when the dock is narrow.
        layout = flowlayout.FlowLayout(margin=0, spacing=6)

        self.server_url_combo = QComboBox()
        self.server_url_combo.setEditable(False)
        self.server_url_combo.setMinimumWidth(260)
        self.server_url_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.server_url_combo.setToolTip(
            "Select an nnU-Net server. Switching while connected disconnects first."
        )
        self._reload_server_url_combo()
        self.server_url_combo.activated.connect(self._on_server_url_activated)
        # Keep old attribute name for any external code that still expects it.
        self.server_url_input = self.server_url_combo
        layout.addWidget(self.server_url_combo)

        self.connect_button = QPushButton("Connect")
        self.connect_button.clicked.connect(self.connect_to_server_clicked)
        layout.addWidget(self.connect_button)

        self.disconnect_button = QPushButton("Disconnect")
        self.disconnect_button.setEnabled(False)
        self.disconnect_button.setToolTip("Sign out and clear all data loaded from this server.")
        self.disconnect_button.clicked.connect(self.disconnect_from_server_clicked)
        layout.addWidget(self.disconnect_button)

        self.ping_button = QPushButton("Ping")
        self.ping_button.clicked.connect(self.ping_clicked)
        layout.addWidget(self.ping_button)

        self.auth_status_label = QLabel("Not signed in")
        self.auth_status_label.setStyleSheet("color: #666;")
        self.auth_status_label.setWordWrap(True)
        layout.addWidget(self.auth_status_label)

        self._server_connected = False
        self.on_server_disconnected = None  # optional callback: () -> None

        return layout

    def _reload_server_url_combo(self):
        """Populate server combo from settings; preserve selection when possible."""
        combo = getattr(self, "server_url_combo", None)
        if combo is None:
            return
        urls = get_nnunet_server_urls()
        selected = get_nnunet_server_url()
        combo.blockSignals(True)
        try:
            combo.clear()
            for url in urls:
                combo.addItem(url)
            idx = combo.findText(selected)
            combo.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            combo.blockSignals(False)

    def _on_server_url_activated(self, index):
        """User picked another server from the dropdown."""
        url = self.server_url_combo.itemText(index).strip()
        if not url:
            return
        if self._server_connected and url != get_nnunet_server_url():
            # Switching servers: drop the session, but keep any open viewer data.
            self.disconnect_from_server(clear_viewer=True)
        set_nnunet_selected_server_url(url, persist=True)

    def _create_dataset_layout(self):
        layout = QVBoxLayout()

        # Filter (same idea as nnUNet Prediction Tool model filter)
        self.dataset_filter_edit = QLineEdit()
        self.dataset_filter_edit.setPlaceholderText(
            "Filter datasets by id, name, description, organ…"
        )
        self.dataset_filter_edit.setClearButtonEnabled(True)
        self.dataset_filter_edit.setEnabled(False)
        self.dataset_filter_edit.setToolTip(
            "Case-insensitive filter over dataset fields "
            "(id, name, description, labels, channel names, etc.). "
            "Connect to the server first."
        )
        self._dataset_filter_debounce_timer = QTimer(self)
        self._dataset_filter_debounce_timer.setSingleShot(True)
        self._dataset_filter_debounce_timer.setInterval(300)
        self._dataset_filter_debounce_timer.timeout.connect(self._apply_dataset_filter)
        self.dataset_filter_edit.textChanged.connect(self._on_dataset_filter_changed)
        layout.addWidget(self.dataset_filter_edit)

        # Label
        self.label = QLabel("Select a Dataset:")
        layout.addWidget(self.label)

        # Dropdown (ComboBox) — items store the dataset dict in UserRole
        self.dataset_dropdown = QComboBox()
        self.dataset_dropdown.setEnabled(False)
        self.dataset_dropdown.setToolTip("Connect to the server first.")
        self._active_dataset_id = None
        self.before_dataset_change = None  # optional callback: () -> bool
        self.on_case_deleted = None  # optional callback: (dataset_id, images_for, num) -> None
        self.dataset_dropdown.currentIndexChanged.connect(self._on_dataset_dropdown_changed)
        layout.addWidget(self.dataset_dropdown)
        self._update_dataset_selection_required_style()

        # Main tab widget to replace all CollapsibleGroupBoxes
        main_tab_widget = QTabWidget()
        
        # === Dataset Tab ===
        dataset_tab_widget = QWidget()
        dataset_tab_layout = QVBoxLayout()
        dataset_tab_layout.setContentsMargins(0, 0, 0, 0)
        
        # Inner Tab Widget for Train/Test (moved from Raw tab)
        inner_tab_widget = QTabWidget()
        
        # Collapsible dataset.json details (collapsed by default)
        self.details_toggle = QToolButton()
        self.details_toggle.setText("dataset.json")
        self.details_toggle.setCheckable(True)
        self.details_toggle.setChecked(False)
        self.details_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.details_toggle.setArrowType(Qt.RightArrow)
        self.details_toggle.setAutoRaise(True)
        self.details_toggle.setToolTip("Show or hide the selected dataset.json contents")
        self.details_toggle.toggled.connect(self._on_dataset_details_toggled)
        dataset_tab_layout.addWidget(self.details_toggle)

        self.details_label = QTextEdit("Dataset details will appear here.")
        self.details_label.setReadOnly(True)
        self.details_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.details_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.details_label.setMinimumHeight(0)
        self.details_label.setMaximumHeight(0)
        self.details_label.setVisible(False)
        dataset_tab_layout.addWidget(self.details_label)

        # Train Image lists
        import nnunet_image_dataset_listwidget
        train_image_list_widget = nnunet_image_dataset_listwidget.nnUnetImageDataSetListWidget('train')
        train_image_list_widget.image_dataset_downloaded.connect(self.handle_image_dataset_downloaded)
        train_image_list_widget.label_dataset_downloaded.connect(self.handle_label_dataset_downloaded)
        train_image_list_widget.post_dataset_clicked.connect(self.handle_image_dataset_listwidget_post_dataset_clicked)
        train_image_list_widget.update_dataset_clicked.connect(self.handle_image_dataset_listwidget_update_dataset_clicked)
        train_image_list_widget.delete_dataset_clicked.connect(self.handle_image_dataset_listwidget_delete_dataset_clicked)
        train_image_list_widget.renumber_dataset_clicked.connect(self.handle_image_dataset_listwidget_renumber_dataset_clicked)
        train_image_list_widget.setMinimumWidth(420)
        train_image_list_widget.setToolTip("Training Images")
        inner_tab_widget.addTab(train_image_list_widget, "Train")
        self.train_image_list_widget = train_image_list_widget
       
        # Test Image lists
        test_image_list_widget = nnunet_image_dataset_listwidget.nnUnetImageDataSetListWidget('test')
        test_image_list_widget.image_dataset_downloaded.connect(self.handle_image_dataset_downloaded)
        test_image_list_widget.label_dataset_downloaded.connect(self.handle_label_dataset_downloaded)
        test_image_list_widget.post_dataset_clicked.connect(self.handle_image_dataset_listwidget_post_dataset_clicked)
        test_image_list_widget.update_dataset_clicked.connect(self.handle_image_dataset_listwidget_update_dataset_clicked)
        test_image_list_widget.delete_dataset_clicked.connect(self.handle_image_dataset_listwidget_delete_dataset_clicked)
        test_image_list_widget.renumber_dataset_clicked.connect(self.handle_image_dataset_listwidget_renumber_dataset_clicked)
        test_image_list_widget.setMinimumWidth(420)
        test_image_list_widget.setToolTip("Test Images")
        inner_tab_widget.addTab(test_image_list_widget, "Test")
        self.test_image_list_widget = test_image_list_widget
        
        dataset_tab_layout.addWidget(inner_tab_widget)
        
       
        dataset_tab_widget.setLayout(dataset_tab_layout)
        main_tab_widget.addTab(dataset_tab_widget, "Dataset")
        

        # === Plan and Preprocess Tab ===
        # Store job_id for status checking
        self.plan_preprocess_job_id = None
        
        preprocessed_tab_widget = QWidget()
        preprocessed_tab_layout = QVBoxLayout()
        preprocessed_tab_layout.setContentsMargins(0, 0, 0, 0)
        
         # Button to run plan and preprocess
        self.plan_preprocess_button = QPushButton("Run Plan and Preprocess")
        self.plan_preprocess_button.clicked.connect(self.run_plan_and_preprocess_clicked)
        preprocessed_tab_layout.addWidget(self.plan_preprocess_button)
        
        # Status text area with scrollbar for long JSON results
        self.worker_status_label = QTextEdit("Worker Status: Not started")
        self.worker_status_label.setReadOnly(True)
        self.worker_status_label.setMaximumHeight(200)  # Limit height to show scrollbar
        preprocessed_tab_layout.addWidget(self.worker_status_label)
        
        # Refresh status button
        self.worker_status_refresh_button = QPushButton("Refresh Worker Status")
        self.worker_status_refresh_button.clicked.connect(self.refresh_plan_and_preprocess_status)
        self.worker_status_refresh_button.setEnabled(False)  # Disabled until job is started
        preprocessed_tab_layout.addWidget(self.worker_status_refresh_button)

        # Status label for preprocessed summary
        self.data_status_label = QLabel("Status: Not loaded")
        self.data_status_label.setWordWrap(True)
        self.data_status_label.setStyleSheet("padding: 5px; border: 1px solid #ccc; background-color: #f9f9f9;")
        preprocessed_tab_layout.addWidget(self.data_status_label)
        
        # Preprocessed files list widget
        self.preprocessed_files_list = QListWidget()
        self.preprocessed_files_list.setMinimumHeight(150)
        self.preprocessed_files_list.itemDoubleClicked.connect(self.on_preprocessed_file_double_clicked)
        preprocessed_tab_layout.addWidget(self.preprocessed_files_list)
        
        # Refresh button for preprocessed files
        self.data_status_refresh_button = QPushButton("Refresh Data Status")
        self.data_status_refresh_button.clicked.connect(self.refresh_preprocessed_files_list)
        preprocessed_tab_layout.addWidget(self.data_status_refresh_button)
        
        preprocessed_tab_widget.setLayout(preprocessed_tab_layout)
        self.plan_preprocess_tab_widget = preprocessed_tab_widget
        main_tab_widget.addTab(preprocessed_tab_widget, "Plan and Preprocess")

        # === Train Tab ===
        # Store job_id for training status checking
        self.train_job_id = None
        
        train_tab_widget = QWidget()
        train_tab_layout = QVBoxLayout()
        train_tab_layout.setContentsMargins(0, 0, 0, 0)
        
        # Button to run training
        self.train_run_button = QPushButton("Run Training")
        self.train_run_button.clicked.connect(self.run_training_clicked)
        train_tab_layout.addWidget(self.train_run_button)
        
        # Status text area with scrollbar for long JSON results
        self.train_status_label = QTextEdit("Training Status: Not started")
        self.train_status_label.setReadOnly(True)
        self.train_status_label.setMaximumHeight(200)  # Limit height to show scrollbar
        train_tab_layout.addWidget(self.train_status_label)
        
        # Refresh status button
        self.train_status_refresh_button = QPushButton("Refresh Training Status")
        self.train_status_refresh_button.clicked.connect(self.refresh_training_status)
        self.train_status_refresh_button.setEnabled(False)  # Disabled until job is started
        train_tab_layout.addWidget(self.train_status_refresh_button)
        
        # Model folder selection
        model_folder_label = QLabel("Model Folder:")
        train_tab_layout.addWidget(model_folder_label)
        
        self.training_model_folder_combo = QComboBox()
        self.training_model_folder_combo.setEditable(False)
        train_tab_layout.addWidget(self.training_model_folder_combo)
        
        # Refresh button for model folders
        self.training_model_folders_refresh_button = QPushButton("Refresh Model Folders")
        self.training_model_folders_refresh_button.clicked.connect(self.refresh_training_model_folders)
        train_tab_layout.addWidget(self.training_model_folders_refresh_button)
        
        # Training log files list widget
        self.training_log_files_list = QListWidget()
        self.training_log_files_list.setMinimumHeight(150)
        self.training_log_files_list.itemDoubleClicked.connect(self.on_training_log_file_double_clicked)
        train_tab_layout.addWidget(self.training_log_files_list)
        
        # Refresh button for training log files
        self.training_log_files_refresh_button = QPushButton("Refresh Training Log Files")
        self.training_log_files_refresh_button.clicked.connect(self.refresh_training_log_files_list)
        train_tab_layout.addWidget(self.training_log_files_refresh_button)
        
        train_tab_widget.setLayout(train_tab_layout)
        self.train_tab_widget = train_tab_widget
        main_tab_widget.addTab(train_tab_widget, "Train")

        # === Predictions Tab ===
        predictions_tab_widget = QWidget()
        predictions_tab_layout = QVBoxLayout()
        predictions_tab_layout.setContentsMargins(0, 0, 0, 0)
        
        # Predictions lists
        import nnunet_predictions_listwidget
        predictions_list_widget = nnunet_predictions_listwidget.nnUnetPredictionsListWidget()
        predictions_list_widget.images_downloaded.connect(self.handle_image_dataset_downloaded)
        predictions_list_widget.post_clicked.connect(self.handle_predictions_listwidget_post_dataset_clicked)
        predictions_list_widget.delete_clicked.connect(self.handle_predictions_listwidget_delete_dataset_clicked)
        predictions_list_widget.setMinimumWidth(200)
        predictions_list_widget.setToolTip("Predictions")
        self.predictions_list_widget = predictions_list_widget
        
        predictions_tab_layout.addWidget(predictions_list_widget)
        predictions_tab_widget.setLayout(predictions_tab_layout)
        self.predictions_tab_widget = predictions_tab_widget
        main_tab_widget.addTab(predictions_tab_widget, "Predictions")

        self.main_tab_widget = main_tab_widget
        layout.addWidget(main_tab_widget)
        self._update_train_role_tabs_visibility()

        return layout
    
    def _create_command_button_layout(self):
        # Button layout
        import flowlayout
        layout = flowlayout.FlowLayout()

        # New Dataset button (enabled after a successful Connect)
        self.new_dataset_button = QPushButton("New Dataset")
        self.new_dataset_button.setEnabled(False)
        self.new_dataset_button.setToolTip("Connect to the server first.")
        self.new_dataset_button.clicked.connect(self.open_new_dataset_dialog)
        layout.addWidget(self.new_dataset_button)

        # Update list (enabled after a successful Connect)
        self.refresh_list_button = QPushButton("Refresh List")
        self.refresh_list_button.setEnabled(False)
        self.refresh_list_button.setToolTip("Connect to the server first.")
        self.refresh_list_button.clicked.connect(self.update_train_test_prediction_lists)
        layout.addWidget(self.refresh_list_button)


        # # push for prediction
        # self.new_dataset_button = QPushButton("Push Image for Prediction")
        # self.new_dataset_button.clicked.connect(self._push_image_for_prediction_clicked)
        # layout.addWidget(self.new_dataset_button)


        return layout
    ""
    def get_exclusive_actions(self):
        """Returns an empty list since there are no exclusive actions."""
        return []
    
    def ping_clicked(self):
        """Ping the nnUNet server to check connectivity."""
        if not nnunet_service.is_authenticated():
            if not self._prompt_login():
                return
        try:
            response_data = nnunet_service.get_ping(self.get_server_url())
            print(f"response_data={response_data}")
            self.log_message.emit("INFO", response_data.get("msg", "No message received"))
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")

    def run_plan_and_preprocess_clicked(self):
        """Handle the Run Plan & Preprocess button click."""
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset first")
            return
        selected_text = dataset.get("id", "")
        dataset_id = dataset.get("id", selected_text)

        try:
            # Disable button while processing
            self.plan_preprocess_button.setEnabled(False)
            self.worker_status_label.setPlainText("Status: Submitting job...")
            
            # Submit the plan and preprocess job
            response_data = nnunet_service.post_plan_and_preprocess_run(self.get_server_url(), dataset_id)
            
            # Store job_id
            self.plan_preprocess_job_id = response_data.get("job_id")
            number_of_jobs_ahead = response_data.get("number_of_jobs_ahead", 0)
            
            # Update UI
            self.worker_status_label.setPlainText(
                f"Status: Job submitted\nJob ID: {self.plan_preprocess_job_id}\n"
                f"Queue position: {number_of_jobs_ahead} jobs ahead"
            )
            self.worker_status_refresh_button.setEnabled(True)
            self.plan_preprocess_button.setEnabled(True)
            
            self.log_message.emit("INFO", f"Plan & Preprocess job submitted: {self.plan_preprocess_job_id}")
            
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
            self.worker_status_label.setPlainText(f"Status: Error - {str(e)}")
            self.plan_preprocess_button.setEnabled(True)
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
            self.worker_status_label.setPlainText(f"Status: Request failed - {str(e)}")
            self.plan_preprocess_button.setEnabled(True)

    def refresh_plan_and_preprocess_status(self):
        """Refresh the status of the plan and preprocess job."""
        if not self.plan_preprocess_job_id:
            self.worker_status_label.setPlainText("Status: No job ID available")
            return

        try:
            status_data = nnunet_service.get_plan_and_preprocess_job_status(
                self.get_server_url(), 
                self.plan_preprocess_job_id
            )
            
            status = status_data.get("status", "unknown")
            progress = status_data.get("progress", "N/A")
            number_of_jobs_ahead = status_data.get("number_of_jobs_ahead", 0)
            
            status_text = (
                f"Status: {status}\n"
                f"Progress: {progress}\n"
                f"Queue position: {number_of_jobs_ahead} jobs ahead"
            )
            
            # Add result or error if available
            if status == "finished":
                result = status_data.get("result")
                if result:
                    # Prettify JSON result
                    try:
                        if isinstance(result, (dict, list)):
                            prettified_result = json.dumps(result, indent=4)
                        else:
                            # Try to parse as JSON string first
                            try:
                                parsed_result = json.loads(str(result))
                                prettified_result = json.dumps(parsed_result, indent=4)
                            except (json.JSONDecodeError, TypeError):
                                prettified_result = str(result)
                        status_text += f"\n\nResult:\n{prettified_result}"
                    except Exception as e:
                        status_text += f"\n\nResult: {str(result)}\n(Error formatting JSON: {e})"
                self.worker_status_label.setPlainText(status_text)
                self.log_message.emit("INFO", f"Plan & Preprocess job finished: {self.plan_preprocess_job_id}")
            elif status == "failed":
                error = status_data.get("error", "Unknown error")
                status_text += f"\n\nError: {error}"
                self.worker_status_label.setPlainText(status_text)
                self.log_message.emit("ERROR", f"Plan & Preprocess job failed: {error}")
            else:
                self.worker_status_label.setPlainText(status_text)
                
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
            self.worker_status_label.setPlainText(f"Status: Error checking status - {str(e)}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
            self.worker_status_label.setPlainText(f"Status: Request failed - {str(e)}")

    def run_training_clicked(self):
        """Handle the Run Training button click."""
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset first")
            return
        selected_text = dataset.get("id", "")
        dataset_id = dataset.get("id", selected_text)

        try:
            # Disable button while processing
            self.train_run_button.setEnabled(False)
            self.train_status_label.setPlainText("Status: Submitting training job...")
            
            # Submit the training job
            response_data = nnunet_service.post_train_run(self.get_server_url(), dataset_id)
            
            # Store job_id
            self.train_job_id = response_data.get("job_id")
            number_of_jobs_ahead = response_data.get("number_of_jobs_ahead", 0)
            
            # Update UI
            self.train_status_label.setPlainText(
                f"Status: Training job submitted\nJob ID: {self.train_job_id}\n"
                f"Queue position: {number_of_jobs_ahead} jobs ahead"
            )
            self.train_status_refresh_button.setEnabled(True)
            self.train_run_button.setEnabled(True)
            
            self.log_message.emit("INFO", f"Training job submitted: {self.train_job_id}")
            
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
            self.train_status_label.setPlainText(f"Status: Error - {str(e)}")
            self.train_run_button.setEnabled(True)
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
            self.train_status_label.setPlainText(f"Status: Request failed - {str(e)}")
            self.train_run_button.setEnabled(True)

    def refresh_training_status(self):
        """Refresh the status of the training job."""
        if not self.train_job_id:
            self.train_status_label.setPlainText("Status: No job ID available")
            return

        try:
            status_data = nnunet_service.get_train_job_status(
                self.get_server_url(), 
                self.train_job_id
            )
            
            status = status_data.get("status", "unknown")
            progress = status_data.get("progress", "N/A")
            number_of_jobs_ahead = status_data.get("number_of_jobs_ahead", 0)
            
            status_text = (
                f"Status: {status}\n"
                f"Progress: {progress}\n"
                f"Queue position: {number_of_jobs_ahead} jobs ahead"
            )
            
            # Add result or error if available
            if status == "finished":
                result = status_data.get("result")
                if result:
                    # Prettify JSON result
                    try:
                        if isinstance(result, (dict, list)):
                            prettified_result = json.dumps(result, indent=4)
                        else:
                            # Try to parse as JSON string first
                            try:
                                parsed_result = json.loads(str(result))
                                prettified_result = json.dumps(parsed_result, indent=4)
                            except (json.JSONDecodeError, TypeError):
                                prettified_result = str(result)
                        status_text += f"\n\nResult:\n{prettified_result}"
                    except Exception as e:
                        status_text += f"\n\nResult: {str(result)}\n(Error formatting JSON: {e})"
                self.train_status_label.setPlainText(status_text)
                self.log_message.emit("INFO", f"Training job finished: {self.train_job_id}")
            elif status == "failed":
                error = status_data.get("error", "Unknown error")
                status_text += f"\n\nError: {error}"
                self.train_status_label.setPlainText(status_text)
                self.log_message.emit("ERROR", f"Training job failed: {error}")
            else:
                self.train_status_label.setPlainText(status_text)
                
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
            self.train_status_label.setPlainText(f"Status: Error checking status - {str(e)}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
            self.train_status_label.setPlainText(f"Status: Request failed - {str(e)}")

    def refresh_training_model_folders(self):
        """Refresh the list of model folders for the selected dataset."""
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset first")
            return
        selected_text = dataset.get("id", "")
        dataset_id = dataset.get("id", selected_text)

        try:
            # Verify combobox exists
            if not hasattr(self, 'training_model_folder_combo') or self.training_model_folder_combo is None:
                print("ERROR: training_model_folder_combo not found!")
                self.log_message.emit("ERROR", "Model folder combobox not initialized")
                return
            
            # Clear existing items
            self.training_model_folder_combo.clear()
            print(f"Refreshing model folders for dataset: {dataset_id}")
            
            # Get list of model folders
            response_data = nnunet_service.get_training_model_folder_names(self.get_server_url(), dataset_id)
            print(f"Response data: {response_data}")
            
            folders = response_data.get("folders", [])
            print(f"Extracted folders: {folders}")
            
            # Populate combobox
            for folder_name in folders:
                print(f"Adding folder to combobox: {folder_name}")
                self.training_model_folder_combo.addItem(folder_name)
            
            if not folders:
                self.training_model_folder_combo.addItem("No model folders available")
                self.training_model_folder_combo.setEnabled(False)
                # Clear log files list when no model folders are available
                if hasattr(self, 'training_log_files_list'):
                    self.training_log_files_list.clear()
            else:
                self.training_model_folder_combo.setEnabled(True)
            
            print(f"Combobox now has {self.training_model_folder_combo.count()} items")
            self.log_message.emit("INFO", f"Found {len(folders)} model folder(s)")
            
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
            self.training_model_folder_combo.clear()
            self.training_model_folder_combo.addItem(f"Error: {str(e)}")
            self.training_model_folder_combo.setEnabled(False)
            # Clear log files list on error
            if hasattr(self, 'training_log_files_list'):
                self.training_log_files_list.clear()
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
            self.training_model_folder_combo.clear()
            self.training_model_folder_combo.addItem(f"Request failed: {str(e)}")
            self.training_model_folder_combo.setEnabled(False)
            # Clear log files list on error
            if hasattr(self, 'training_log_files_list'):
                self.training_log_files_list.clear()
        except Exception as e:
            print(f"Unexpected error in refresh_training_model_folders: {e}")
            import traceback
            traceback.print_exc()
            self.log_message.emit("ERROR", f"Unexpected error: {e}")
            self.training_model_folder_combo.clear()
            self.training_model_folder_combo.addItem(f"Error: {str(e)}")
            self.training_model_folder_combo.setEnabled(False)
            # Clear log files list on error
            if hasattr(self, 'training_log_files_list'):
                self.training_log_files_list.clear()

    def refresh_training_log_files_list(self):
        """Refresh the list of training log files for the selected dataset and model folder."""
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset first")
            return
        selected_text = dataset.get("id", "")

        # Check if model folder is selected
        model_folder_name = self.training_model_folder_combo.currentText()
        if not model_folder_name or model_folder_name == "" or model_folder_name.startswith("Error:") or model_folder_name.startswith("No model") or model_folder_name.startswith("Request failed"):
            self.log_message.emit("INFO", "Please select a model folder first")
            return

        dataset_id = dataset.get("id", selected_text)

        try:
            # Clear existing items
            self.training_log_files_list.clear()
            
            # Get list of training log files
            response_data = nnunet_service.get_training_log_files(self.get_server_url(), dataset_id, model_folder_name)
            files = response_data.get("files", [])
            
            # Populate list widget
            for file_name in files:
                item = QListWidgetItem(file_name)
                self.training_log_files_list.addItem(item)
            
            if not files:
                item = QListWidgetItem("No training log files available")
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)  # Disable the item
                self.training_log_files_list.addItem(item)
            
            self.log_message.emit("INFO", f"Found {len(files)} training log file(s)")
            
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
            self.training_log_files_list.clear()
            item = QListWidgetItem(f"Error: {str(e)}")
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            self.training_log_files_list.addItem(item)
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
            self.training_log_files_list.clear()
            item = QListWidgetItem(f"Request failed: {str(e)}")
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            self.training_log_files_list.addItem(item)

    def on_training_log_file_double_clicked(self, item):
        """Handle double-click on a training log file to show its content."""
        file_name = item.text()
        
        # Skip if it's an error or empty message
        if not file_name or file_name.startswith("Error:") or file_name.startswith("No training") or file_name.startswith("Request failed"):
            return
        
        selected_text = self.dataset_dropdown.currentText()
        if not self._selected_dataset():
            self.log_message.emit("INFO", "Please select a dataset first")
            return

        # Check if model folder is selected
        model_folder_name = self.training_model_folder_combo.currentText()
        if not model_folder_name or model_folder_name == "" or model_folder_name.startswith("Error:") or model_folder_name.startswith("No model") or model_folder_name.startswith("Request failed"):
            self.log_message.emit("INFO", "Please select a model folder first")
            return

        dataset = self._selected_dataset()
        dataset_id = dataset.get("id", selected_text)

        try:
            # Get file content
            response_data = nnunet_service.get_training_file_content(
                self.get_server_url(), 
                dataset_id,
                model_folder_name,
                file_name
            )
            
            content = response_data.get("content", "")
            
            # Show content in dialog
            dialog = FileContentDialog(file_name, content, self.dock_widget)
            dialog.exec_()
            
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
            QMessageBox.warning(self.dock_widget, "Error", f"Failed to load file content: {str(e)}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
            QMessageBox.warning(self.dock_widget, "Error", f"Request failed: {str(e)}")

    def refresh_preprocessed_files_list(self):
        """Refresh the list of preprocessed files and summary status for the selected dataset."""
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset first")
            return
        selected_text = dataset.get("id", "")
        dataset_id = dataset.get("id", selected_text)

        try:
            # Get preprocessed summary first
            try:
                summary_response = nnunet_service.get_preprocessed_summary(self.get_server_url(), dataset_id)
                summary = summary_response.get("summary", {})
                
                # Build status text with requested fields
                status_text_parts = []
                
                status = summary.get("status", "Unknown")
                status_text_parts.append(f"<b>Data Status:</b> {status}")
                
                finished_at = summary.get("finished_at", "N/A")
                if finished_at != "N/A":
                    status_text_parts.append(f"<b>Finished at:</b> {finished_at}")
                
                execution_seconds = summary.get("execution_seconds")
                if execution_seconds is not None:
                    status_text_parts.append(f"<b>Execution time:</b> {execution_seconds:.2f} seconds")
                
                stderr = summary.get("stderr", "")
                if stderr:
                    status_text_parts.append(f"<b>Error:</b> {stderr}")
                else:
                    status_text_parts.append(f"<b>Error:</b> (empty)")
                
                status_text = "<br>".join(status_text_parts)
                self.data_status_label.setText(status_text)
                
            except Exception as e:
                print(f"Error getting summary: {e}")
                self.data_status_label.setText(f"Status: Error loading summary - {str(e)}")
            
            # Clear existing items
            self.preprocessed_files_list.clear()
            
            # Get list of preprocessed files
            response_data = nnunet_service.get_preprocessed_files(self.get_server_url(), dataset_id)
            files = response_data.get("files", [])
            
            # Populate list widget
            for file_name in files:
                item = QListWidgetItem(file_name)
                self.preprocessed_files_list.addItem(item)
            
            if not files:
                item = QListWidgetItem("No preprocessed files available")
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)  # Disable the item
                self.preprocessed_files_list.addItem(item)
            
            self.log_message.emit("INFO", f"Found {len(files)} preprocessed file(s)")
            
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
            self.data_status_label.setText(f"Status: Error - {str(e)}")
            self.preprocessed_files_list.clear()
            item = QListWidgetItem(f"Error: {str(e)}")
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            self.preprocessed_files_list.addItem(item)
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
            self.data_status_label.setText(f"Status: Request failed - {str(e)}")
            self.preprocessed_files_list.clear()
            item = QListWidgetItem(f"Request failed: {str(e)}")
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            self.preprocessed_files_list.addItem(item)

    def on_preprocessed_file_double_clicked(self, item):
        """Handle double-click on a preprocessed file to show its content."""
        file_name = item.text()
        
        # Skip if it's an error or empty message
        if not file_name or file_name.startswith("Error:") or file_name.startswith("No preprocessed") or file_name.startswith("Request failed"):
            return
        
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset first")
            return
        selected_text = dataset.get("id", "")
        dataset_id = dataset.get("id", selected_text)

        try:
            # Get file content
            response_data = nnunet_service.get_preprocessed_file_content(
                self.get_server_url(), 
                dataset_id, 
                file_name
            )
            
            content = response_data.get("content", "")
            
            # Show content in dialog
            dialog = FileContentDialog(file_name, content, self.dock_widget)
            dialog.exec_()
            
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
            QMessageBox.critical(self.dock_widget, "Error", f"Failed to load file content: {e}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
            QMessageBox.critical(self.dock_widget, "Error", f"Request failed: {e}")

    def open_new_dataset_dialog(self):
        """Opens the New Dataset Dialog."""
        dialog = NewDatasetDialog()
        if dialog.exec_():  # If the user clicks "Create"
            new_dataset = dialog.new_dataset
            if new_dataset:

                # 2D datasets store planar images.
                new_dataset["tensorImageSize"] = "2D"
                new_dataset["file_ending"] = ".mha"

                try:
                    response_data = nnunet_service.post_dataset_json(self.get_server_url(), new_dataset)

                    # dataset from the server
                    new_dataset = response_data["dataset"]
                    if not self._is_2d_dataset(new_dataset):
                        self.log_message.emit("ERROR", "The server did not return a 2D dataset.")
                        QMessageBox.warning(
                            self.main_widget,
                            "New Dataset",
                            "Only 2D datasets are shown. The server response was not a 2D dataset.",
                        )
                        return

                    self.datasets.append(new_dataset)
                    self._populate_dataset_dropdown(preferred_dataset_id=new_dataset["id"])
                    self._active_dataset_id = new_dataset.get("id")
                    self._on_dataset_selected()  # Show details
                    self._update_dataset_selection_required_style()

                    print(f"response_data={response_data}")
                    self.log_message.emit("INFO", response_data.get("message", "No message received"))
                except nnunet_service.ServerError as e:
                    print(f"Server error: {e}")
                    self.log_message.emit("ERROR", f"Server error: {e}")
                except requests.exceptions.RequestException as e:
                    print(f"Request failed: {e}")
                    self.log_message.emit("ERROR", f"Request failed: {e}")
    
    def get_selected_dataset_id(self):
        dataset = self._selected_dataset()
        if dataset:
            return dataset.get("id")
        text = self.dataset_dropdown.currentText()
        if text in ("", "No datasets available", "(no matching datasets)"):
            return None
        return text

    def _dataset_search_text(self, dataset: dict) -> str:
        """Flatten string values in a dataset dict for case-insensitive filtering."""
        def _collect(obj, depth=0):
            if depth > 5:
                return
            if isinstance(obj, str):
                yield obj
            elif isinstance(obj, dict):
                for v in obj.values():
                    yield from _collect(v, depth + 1)
            elif isinstance(obj, (list, tuple)):
                for v in obj:
                    yield from _collect(v, depth + 1)
            elif obj is not None and not isinstance(obj, (bool, bytes)):
                yield str(obj)
        return " ".join(_collect(dataset))

    def _is_2d_dataset(self, dataset):
        if not isinstance(dataset, dict):
            return False
        return str(dataset.get("tensorImageSize") or "").strip().upper() == "2D"

    def _keep_2d_datasets(self, datasets):
        return [d for d in (datasets or []) if self._is_2d_dataset(d)]

    def _filtered_datasets(self):
        query = (self.dataset_filter_edit.text() or "").strip().lower()
        datasets = self._keep_2d_datasets(self.datasets)
        if not query:
            return datasets
        return [d for d in datasets if query in self._dataset_search_text(d).lower()]

    def _selected_dataset(self):
        """Return the dataset dict currently selected in the dropdown, or None."""
        data = self.dataset_dropdown.currentData()
        if isinstance(data, dict):
            return data
        # Fallback: look up by displayed id in the full list.
        text = self.dataset_dropdown.currentText()
        if not text or text in ("No datasets available", "(no matching datasets)"):
            return None
        for dataset in self.datasets or []:
            if dataset.get("id") == text:
                return dataset
        return None

    def _replace_dataset_by_id(self, dataset_id, merged):
        """Replace a dataset entry in self.datasets and refresh the combo item data."""
        if not dataset_id:
            return
        for i, dataset in enumerate(self.datasets or []):
            if dataset.get("id") == dataset_id:
                self.datasets[i] = merged
                break
        # Keep combo item data in sync if that dataset is currently listed.
        for i in range(self.dataset_dropdown.count()):
            data = self.dataset_dropdown.itemData(i)
            if isinstance(data, dict) and data.get("id") == dataset_id:
                self.dataset_dropdown.setItemData(i, merged)
                break

    def _combo_index_for_dataset_id(self, dataset_id):
        if not dataset_id:
            return -1
        for i in range(self.dataset_dropdown.count()):
            data = self.dataset_dropdown.itemData(i)
            if isinstance(data, dict) and data.get("id") == dataset_id:
                return i
            if self.dataset_dropdown.itemText(i) == dataset_id:
                return i
        return -1

    def _populate_dataset_dropdown(self, preferred_dataset_id=None):
        """Fill the dataset combo from the current filter; preserve selection when possible."""
        preferred = preferred_dataset_id
        if preferred is None:
            current = self._selected_dataset()
            if current:
                preferred = current.get("id")
            elif self._active_dataset_id:
                preferred = self._active_dataset_id

        self.dataset_dropdown.blockSignals(True)
        try:
            self.dataset_dropdown.clear()
            filtered = self._filtered_datasets()
            if not self.datasets:
                self.dataset_dropdown.addItem("No datasets available")
            elif not filtered:
                self.dataset_dropdown.addItem("(no matching datasets)")
            else:
                for dataset in filtered:
                    dataset_id = dataset.get("id", "?")
                    self.dataset_dropdown.addItem(str(dataset_id), dataset)

            target_index = self._combo_index_for_dataset_id(preferred)
            self.dataset_dropdown.setCurrentIndex(target_index)
        finally:
            self.dataset_dropdown.blockSignals(False)

        selected = self._selected_dataset()
        selected_id = selected.get("id") if selected else None
        if selected_id != self._active_dataset_id:
            # Selection changed due to filter/repopulation — load it.
            if selected_id is not None:
                self._active_dataset_id = selected_id
                self._on_dataset_selected()
            elif preferred and self._combo_index_for_dataset_id(preferred) < 0:
                # Active dataset filtered out of the list; keep loaded data but
                # leave combo unselected.
                pass
        self._update_dataset_selection_required_style()

    def _on_dataset_filter_changed(self, _text: str = ""):
        # Debounce so filtering waits until typing pauses.
        self._dataset_filter_debounce_timer.start()

    def _apply_dataset_filter(self):
        if not self.datasets:
            return
        self._populate_dataset_dropdown(preferred_dataset_id=self._active_dataset_id)

    def get_seletect_train_image_name(self):
        selected_item = self.train_image_list_widget.currentItem()
        if not selected_item:
            return None
        return selected_item.text()

    def get_seletect_test_image_name(self):
        selected_item = self.test_image_list_widget.currentItem()
        if not selected_item:
            return None
        return selected_item.text()

    def pull_seleted_image_dataset(self, images_for='train'):
        pass

    # def on_train_listwidget_item_double_clicked(self,item):
    #     self.pull_seleted_image_dataset('train')
              
    # def on_test_listwidget_item_double_clicked(self,item):
    #     self.pull_seleted_image_dataset('test')

    def _persist_window_level(self, dataset_id, images_for, num):
        get_wl = getattr(self, "get_window_level", None)
        if not callable(get_wl):
            return
        wl = get_wl()
        if not wl:
            return
        window = wl.get("window")
        level = wl.get("level")
        if window is None or level is None:
            return
        try:
            response = nnunet_service.get_image_meta(
                self.get_server_url(), dataset_id, images_for, num
            )
            meta = response.get("meta") if isinstance(response.get("meta"), dict) else {}
            meta = dict(meta)
            meta["window_level"] = {"window": float(window), "level": float(level)}
            nnunet_service.update_image_meta(
                self.get_server_url(), dataset_id, images_for, num, meta
            )
            self.log_message.emit(
                "INFO",
                f"Saved window/level for case {num}: window={window}, level={level}",
            )
        except Exception as e:
            print(f"Failed to persist window/level: {e}")
            self.log_message.emit("ERROR", f"Failed to persist window/level: {e}")

    def handle_image_dataset_downloaded(self, image_path, labels_path, list_widget):
        self._pending_load_window_level = getattr(list_widget, "_pending_load_window_level", None)
        self._pending_load_case = getattr(list_widget, "_pending_load_case", None)
        self._load_completed = False
        self.image_dataset_downloaded.emit(image_path, labels_path, self)
        # Propagate success back to the list widget (it owns the optional label prompt).
        if list_widget is not None:
            list_widget._load_completed = bool(getattr(self, "_load_completed", False))

    def handle_label_dataset_downloaded(self, labels_path, list_widget):
        self.label_dataset_downloaded.emit(labels_path, self)

    def handle_image_dataset_listwidget_post_dataset_clicked(self, dataset_id, images_for, sender):
        self.post_image_and_labels(images_for)

    def handle_image_dataset_listwidget_update_dataset_clicked(self, dataset_id, images_for, num, sender):
        self.update_image_and_labels(images_for, num)

    def handle_image_dataset_listwidget_delete_dataset_clicked(self, dataset_id, images_for, num, sender):
        self.delete_image_and_labels(images_for, num)

    def handle_image_dataset_listwidget_renumber_dataset_clicked(self, dataset_id, images_for, sender):
        self.renumber_image_sets(images_for)

    def handle_predictions_listwidget_post_dataset_clicked(self, dataset_id, sender):
        print('posting a prediction request')
        self.post_image_for_prediction()

    def handle_predictions_listwidget_delete_dataset_clicked(self, dataset_id, req_id, sender):
        print(f'deleting a prediction request: dataset_id={dataset_id}, req_id={req_id}')
        self.delete_prediction(req_id)

    def post_image_and_labels(self, images_for):
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset to add images to")
            return
        selected_text = dataset.get("id", "")

        try:
            if "id" in dataset:
                dataset_id = dataset["id"]
            else:
                dataset_id = selected_text

            with qt_tools.busy_progress(
                self.dock_widget,
                title="Appending Image Set",
                label="Preparing image and label files...",
            ):
                image_path, labels_path = self.save_image_and_combined_label_to_temp_folder(dataset)
                qt_tools.update_busy_progress(label="Uploading new image set...")
                dataset_updated = nnunet_service.post_image_and_labels(
                    self.get_server_url(), dataset_id, images_for, image_path, labels_path
                )
                print(f"response_data={dataset_updated}")
                self.log_message.emit("INFO", f"dateset_updated={dataset_updated}")

                new_num = None
                dataset_json = {}
                if isinstance(dataset_updated, dict):
                    new_num = dataset_updated.get("num")
                    dataset_json = dataset_updated.get("dataset_json") or {
                        k: v for k, v in dataset_updated.items()
                        if k not in ("num", "dataset_json")
                    }
                if new_num is not None:
                    self._persist_window_level(dataset_id, images_for, int(new_num))

                merged = dict(dataset)
                merged.update(dataset_json or {})
                self._replace_dataset_by_id(dataset.get("id"), merged)
                self._on_dataset_selected()

        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")

    def _normalize_label_name(self, name):
        """Case-insensitive label name with leading/trailing whitespace removed."""
        return str(name or "").strip().lower()

    def _dataset_label_name_to_value(self, dataset):
        """Return {normalized_label_name: int_value} from dataset.json (skip background 0)."""
        labels = dataset.get("labels") or {}
        mapping = {}
        for name, pixel_value in labels.items():
            try:
                value = int(pixel_value)
            except (TypeError, ValueError):
                continue
            if value <= 0:
                continue
            key = self._normalize_label_name(name)
            if not key:
                continue
            if key in mapping and mapping[key] != value:
                print(
                    f"Warning: dataset.json has duplicate label name '{name}' "
                    f"after normalize; keeping value {mapping[key]}, ignoring {value}."
                )
                continue
            mapping[key] = value
        return mapping

    def _find_layer_by_label_name(self, label_name):
        """Find a segmentation layer by normalized label name."""
        target = self._normalize_label_name(label_name)
        if not target:
            return None
        for name, _layer in self._iter_segmentation_layers():
            if self._normalize_label_name(name) == target:
                return name
        return None

    def _iter_segmentation_layers(self):
        layers = getattr(self.segmentation_list_manager, "segmentation_layers", None) or {}
        return list(layers.items())

    def _find_unmatched_layers_for_nnunet(self, dataset):
        """Layers present in the UI whose names are not in dataset.json labels."""
        expected = set(self._dataset_label_name_to_value(dataset).keys())
        unmatched = []
        for name, _layer in self._iter_segmentation_layers():
            if self._normalize_label_name(name) not in expected:
                unmatched.append(name)
        return unmatched

    def _warn_unmatched_layers_not_saved_to_server(self, unmatched):
        if not unmatched:
            return
        nl = chr(10)
        names = nl.join(f"  - {name}" for name in unmatched)
        msg = (
            "The following segmentation layer(s) are not listed in dataset.json "
            "labels, so they will NOT be packed into the label image sent to the "
            "nnU-Net server:"
            + nl + nl
            + names
            + nl + nl
            + "Only layers whose names match dataset.json (case-insensitive, "
            "trimmed; e.g. 'bladder' -> 1) are uploaded. Unmatched layers remain "
            "in the app and are still included when you use Save Workspace (local)."
        )
        QMessageBox.warning(
            self.dock_widget,
            "Layers not saved to nnU-Net",
            msg,
        )
        self.log_message.emit(
            "WARNING",
            "nnU-Net save skipped unmatched layers: " + ", ".join(unmatched),
        )

    def save_image_and_combined_label_to_temp_folder(self, dataset, warn_unmatched=True):
        """Pack the base image + multi-class label for nnU-Net upload.

        Label packing rules:
        - dataset.json 'labels' maps name -> integer class id (e.g. bladder -> 1).
        - Each matching segmentation layer (binary mask) is written with that
          integer as the pixel value in the combined label image.
        - Layers whose names are not in dataset.json are omitted from the
          server upload (Save Workspace still stores them locally).
        """
        vtk_image = self.segmentation_list_manager.get_base_vtk_image()
        if vtk_image is None:
            raise ValueError("No base image is loaded.")

        label_name_to_value = self._dataset_label_name_to_value(dataset)
        unmatched = self._find_unmatched_layers_for_nnunet(dataset)
        if warn_unmatched:
            self._warn_unmatched_layers_not_saved_to_server(unmatched)

        vtk_label_image_list = []
        label_values = []
        layers = dict(self._iter_segmentation_layers())
        for name, pixel_value in label_name_to_value.items():
            layer_name = self._find_layer_by_label_name(name)
            layer = layers.get(layer_name) if layer_name else None
            if layer is None:
                print(
                    f"Warning: dataset.json label '{name}'={pixel_value} has no matching layer; treated as empty."
                )
                continue
            vtk_label_image_list.append(layer.segmentation)
            label_values.append(pixel_value)

        from itkvtk import vtk_to_sitk
        from itk import combine_sitk_labels, save_sitk_image

        if vtk_label_image_list:
            sitk_label_list = [vtk_to_sitk(vtk_label) for vtk_label in vtk_label_image_list]
            sitk_labels = combine_sitk_labels(sitk_label_list, label_values)
        else:
            empty_vtk = self.segmentation_list_manager.create_empty_segmentation()
            sitk_labels = vtk_to_sitk(empty_vtk)

        # save the files to a temporary folders
        temp_dir = conf['temp_dir']
        import time
        sec = int(time.time())  # Current time in seconds
        import os
        image_path = os.path.join(temp_dir, f'image_{sec}.mha')
        labels_path = os.path.join(temp_dir, f'labels_{sec}.mha')

        print(f'saving image to {image_path}')
        save_sitk_image(vtk_to_sitk(vtk_image), image_path, save_as_2d_if_single_slice_3d_image=True)

        print(f'saving labels to {labels_path}')
        save_sitk_image(sitk_labels, labels_path, save_as_2d_if_single_slice_3d_image=True)

        return image_path, labels_path

    def save_image_to_temp_folder(self, dataset):
        # get vtk image and label list
        vtk_image = self.segmentation_list_manager.get_base_vtk_image()

        # save the files to a temporary folders
        temp_dir = conf['temp_dir']
        import time
        sec = int(time.time())  # Current time in seconds
        import os
        image_path = os.path.join(temp_dir, f'image_{sec}.mha')

        print(f'saving image to {image_path}')
        from itk import save_sitk_image
        from itkvtk import vtk_to_sitk
        save_sitk_image(vtk_to_sitk(vtk_image), image_path, save_as_2d_if_single_slice_3d_image=True)
        
        return image_path

    def update_image_and_labels(self, images_for, num, quiet=False):
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset to add images to")
            return False
        selected_text = dataset.get("id", "")

        try:
            if "id" in dataset:
                dataset_id = dataset["id"]
            else:
                dataset_id = selected_text

            with qt_tools.busy_progress(
                self.dock_widget,
                title="Saving",
                label=f"Saving image/label/meta for case {num}...",
            ):
                qt_tools.update_busy_progress(label="Preparing image and label files...")
                image_path, labels_path = self.save_image_and_combined_label_to_temp_folder(dataset)
                qt_tools.update_busy_progress(label=f"Uploading image/label for case {num}...")
                dataset_updated = nnunet_service.update_image_and_labels(
                    self.get_server_url(), dataset_id, images_for, num, image_path, labels_path
                )

            print(f"response_data={dataset_updated}")
            self.log_message.emit("INFO", f"dateset_updated={dataset_updated}")

            label_result = (dataset_updated or {}).get("label") or {}
            meta = label_result.get("meta") or {}

            self._persist_window_level(dataset_id, images_for, num)

            list_widget = (
                self.train_image_list_widget
                if images_for == "train"
                else self.test_image_list_widget
            )
            list_widget.mark_label_exists(num)
            if hasattr(list_widget, "update_label_meta_row"):
                list_widget.update_label_meta_row(num, meta)

            if not quiet:
                modified_by = meta.get("modified_by") or ""
                modified_at = meta.get("modified_at") or ""
                msg = (
                    "Image/label updated for case %s.%sModified by: %s%sModified at: %s"
                    % (num, chr(10), modified_by, chr(10), modified_at)
                )
                self.show_msgbox_info(
                    title="Update Complete",
                    msg=msg,
                    parent=self.dock_widget,
                )

            try:
                self.segmentation_list_manager.reset_modified()
            except Exception:
                pass
            on_saved = getattr(self, "on_case_saved", None)
            if callable(on_saved):
                try:
                    on_saved()
                except Exception:
                    pass
            return True

        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
            self.show_msgbox_error(title="Update Failed", msg=str(e), parent=self.dock_widget)
            return False
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
            self.show_msgbox_error(title="Update Failed", msg=str(e), parent=self.dock_widget)
            return False


    def delete_image_and_labels(self, images_for, num):
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset to add images to")
            return
        selected_text = dataset.get("id", "")

        try:
            if "id" in dataset:
                dataset_id = dataset["id"]
            else:
                dataset_id = selected_text

            with qt_tools.busy_progress(
                self.dock_widget,
                title="Deleting",
                label=f"Deleting image/label for case {num}...",
            ):
                delete_info = nnunet_service.delete_image_and_labels(
                    self.get_server_url(), dataset_id, images_for, num
                )
                print(f"response_data={delete_info}")
                self.log_message.emit("INFO", f"dateset_updated={delete_info}")

                dataset_updated = delete_info["dataset_json"]
                merged = dict(dataset)
                merged.update(dataset_updated or {})
                self._replace_dataset_by_id(dataset.get("id"), merged)
                self._on_dataset_selected()

            # Close the viewer if the deleted case is currently open.
            callback = getattr(self, "on_case_deleted", None)
            if callable(callback):
                try:
                    callback(dataset_id, images_for, int(num))
                except Exception as e:
                    print(f"on_case_deleted failed: {e}")

        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")

    def renumber_image_sets(self, images_for):
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset first")
            return
        selected_text = dataset.get("id", "")
        dataset_id = dataset.get("id") or selected_text

        confirm_msg = (
            "Renumber %s cases in '%s' to sequential 0..N-1?%s%s"
            "Case numbers will change to close gaps (required by nnU-Net). "
            "Relative order is preserved."
        ) % (images_for, dataset_id, chr(10), chr(10))
        confirmed = qt_tools.show_msgbox_yes_no(
            title="Renumber Images",
            msg=confirm_msg,
            parent=self.dock_widget,
        )
        if not confirmed:
            return

        try:
            with qt_tools.busy_progress(
                self.dock_widget,
                title="Renumbering",
                label=f"Renumbering {images_for} image sets...",
            ):
                result = nnunet_service.renumber_image_sets(
                    self.get_server_url(), dataset_id, images_for
                )
                print(f"response_data={result}")
                self.log_message.emit("INFO", f"renumber_result={result}")

                dataset_updated = (result or {}).get("dataset_json") or {}
                merged = dict(dataset)
                merged.update(dataset_updated)
                self._replace_dataset_by_id(dataset.get("id"), merged)
                self._on_dataset_selected()

            mapping = (result or {}).get("mapping") or []
            if mapping:
                lines = ["%s -> %s" % (m.get("old_num"), m.get("new_num")) for m in mapping]
                detail = chr(10).join(lines[:20])
                if len(lines) > 20:
                    detail += chr(10) + ("... and %s more" % (len(lines) - 20))
                msg = "Renumbered %s case(s) in %s:%s%s" % (len(mapping), images_for, chr(10), detail)
            else:
                msg = "No renumbering needed for %s; cases were already sequential." % images_for
            self.show_msgbox_info(title="Renumber Complete", msg=msg, parent=self.dock_widget)

        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
            self.show_msgbox_error(title="Renumber Failed", msg=str(e), parent=self.dock_widget)
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
            self.show_msgbox_error(title="Renumber Failed", msg=str(e), parent=self.dock_widget)

    def post_image_for_prediction(self):
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset to add images to")
            return
        selected_text = dataset.get("id", "")

        """updating the images and labels"""
        try:
            if "id" in dataset:
                dataset_id = dataset["id"]
            else:
                dataset_id = selected_text

            image_path = self.save_image_to_temp_folder(dataset)

            import os

            requester_id = "vtk_image_labeler_2d"
            image_id = os.path.basename(image_path)
            req_metadata = {
                            "requester_id": requester_id,
                            "image_id": image_id,
                            "user": "Jinkoo Kim",
                            "email": "jinkoo.kim@stonybrookmedicine.edu",
                            "institution": "Stony Brook" ,
                            "notes": "submitted for predition"
                        }

            # Show dialog to edit metadata
            from metadata_dialog import MetadataDialog
            dialog = MetadataDialog(req_metadata, self.dock_widget)
            if dialog.exec_() != QDialog.Accepted:
                self.log_message.emit("INFO", "Metadata input canceled.")
                return

            req_metadata = dialog.get_metadata()

            req_metadata['dataset_id'] = dataset_id

            #requester_id = req_metadata["requester_id"]
            image_id = req_metadata["image_id"]

            req_response = nnunet_service.post_image_for_prediction(self.get_server_url(), dataset_id, image_path, requester_id, image_id, req_metadata)
            print(f"response_data={req_response}")
            self.log_message.emit("INFO",f"dateset_updated={req_response}")

            # this is a rough way to refresh the prediction list (this will also update the train/terst image list as well)
            self._on_dataset_selected()
       
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")


    def delete_prediction(self, req_id):
        dataset = self._selected_dataset()
        if not dataset:
            self.log_message.emit("INFO", "Please select a dataset first!")
            return
        selected_dataset_text = dataset.get("id", "")

        """deleting the images and labels"""
        try:
            if "id" in dataset:
                dataset_id = dataset["id"]
            else:
                dataset_id = selected_dataset_text

            delete_info = nnunet_service.delete_prediction(self.get_server_url(), dataset_id, req_id)
            print(f"response_data={delete_info}")
            self.log_message.emit("INFO",f"delete_info={delete_info}")
       
            # update the list
            self._on_dataset_selected()  

        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
            self.log_message.emit("ERROR", f"Server error: {e}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
            self.log_message.emit("ERROR", f"Request failed: {e}")
    def get_server_url(self):
        """Retrieve the currently selected nnU-Net server URL."""
        combo = getattr(self, "server_url_combo", None)
        if combo is not None and combo.currentText().strip():
            return combo.currentText().strip().rstrip("/")
        return get_nnunet_server_url()

    def _set_server_command_buttons_enabled(self, enabled):
        """Enable/disable dataset commands that require an active server session."""
        enabled = bool(enabled)
        for name in ("new_dataset_button", "refresh_list_button"):
            btn = getattr(self, name, None)
            if btn is None:
                continue
            btn.setEnabled(enabled)
            btn.setToolTip("" if enabled else "Connect to the server first.")

        dropdown = getattr(self, "dataset_dropdown", None)
        if dropdown is not None:
            dropdown.setEnabled(enabled)
            if not enabled:
                dropdown.setToolTip("Connect to the server first.")
            self._update_dataset_selection_required_style()

        filter_edit = getattr(self, "dataset_filter_edit", None)
        if filter_edit is not None:
            filter_edit.setEnabled(enabled)
            filter_edit.setToolTip(
                "Case-insensitive filter over dataset fields "
                "(id, name, description, labels, channel names, etc.)."
                if enabled
                else "Connect to the server first."
            )

    def _set_connection_ui_state(self, connected: bool):
        """Update Connect/Disconnect/server-selector enabled state."""
        self._server_connected = bool(connected)
        if hasattr(self, "connect_button") and self.connect_button is not None:
            self.connect_button.setEnabled(not connected)
            self.connect_button.setToolTip(
                "Already connected. Disconnect first to switch users/servers."
                if connected
                else "Sign in and load datasets from the selected server."
            )
        if hasattr(self, "disconnect_button") and self.disconnect_button is not None:
            self.disconnect_button.setEnabled(connected)
        combo = getattr(self, "server_url_combo", None)
        if combo is not None:
            # Allow picking another server anytime; switching while connected disconnects.
            combo.setEnabled(True)

    def apply_settings_from_config(self):
        """Refresh connection UI from the shared settings singleton."""
        self._reload_server_url_combo()

    def _registration_url(self):
        from nnunet_login_dialog import default_registration_url
        override = (conf.get("keycloak_registration_url") or "").strip()
        if override:
            return override
        return default_registration_url(
            conf.get("keycloak_url") or "https://login.apps.myphysics.net",
            conf.get("keycloak_realm") or "myphysics",
        )

    def _update_auth_status_label(self):
        if not hasattr(self, "auth_status_label") or self.auth_status_label is None:
            return
        session = nnunet_service.get_auth_session()
        email = session.get("email")
        if session.get("token") and email:
            role = "admin" if session.get("is_admin") else "user"
            if nnunet_service.has_nnunet_train_role():
                role = f"{role}+train"
            self.auth_status_label.setText(f"Signed in: {email} ({role})")
            self.auth_status_label.setStyleSheet("color: #2e7d32;")
        else:
            self.auth_status_label.setText("Not signed in")
            self.auth_status_label.setStyleSheet("color: #666;")

    def _update_train_role_tabs_visibility(self):
        """Show Plan/Preprocess, Train, Predictions only for nnunet-train users."""
        tabs = getattr(self, "main_tab_widget", None)
        if tabs is None:
            return

        can_train = nnunet_service.has_nnunet_train_role()
        train_pages = [
            getattr(self, "plan_preprocess_tab_widget", None),
            getattr(self, "train_tab_widget", None),
            getattr(self, "predictions_tab_widget", None),
        ]

        current = tabs.currentWidget()
        for page in train_pages:
            if page is None:
                continue
            idx = tabs.indexOf(page)
            if idx < 0:
                continue
            tabs.setTabVisible(idx, can_train)

        # If the active tab was hidden, fall back to Dataset.
        if current is not None and tabs.indexOf(current) >= 0 and not tabs.isTabVisible(tabs.indexOf(current)):
            tabs.setCurrentIndex(0)

    def _prompt_login(self):
        """Show Keycloak login dialog. Returns True on success."""
        from PyQt5.QtCore import QSettings
        from PyQt5.QtWidgets import QMessageBox
        from nnunet_login_dialog import NnUNetLoginDialog

        server_url = self.get_server_url().strip()
        if not server_url:
            QMessageBox.warning(
                self.main_widget,
                "Connect",
                "Enter the nnU-Net server URL first.",
            )
            return False

        settings = QSettings("vtk_image_labeler_2d", "nnunet")
        last_email = settings.value("last_login_email", "") or ""

        dialog = NnUNetLoginDialog(
            server_url=server_url,
            registration_url=self._registration_url(),
            parent=self.main_widget,
            initial_email=last_email,
        )
        if dialog.exec_() != dialog.Accepted:
            return False

        self._update_auth_status_label()
        self._update_train_role_tabs_visibility()
        self.log_message.emit(
            "INFO",
            f"Signed in as {nnunet_service.get_auth_session().get('email')}",
        )
        return True

    def connect_to_server_clicked(self):
        """Login (Keycloak), then fetch datasets and populate dropdown list."""
        selected_url = self.get_server_url().strip()
        if not selected_url:
            self.show_msgbox_error(
                title="Connect",
                msg="Select an nnU-Net server URL first.",
                parent=self.main_widget,
            )
            return

        # Persist selection before login so helpers/other widgets use the same URL.
        set_nnunet_selected_server_url(selected_url, persist=True)

        if not self._prompt_login():
            return

        self.dataset_dropdown.blockSignals(True)
        try:
            self.dataset_dropdown.clear()
            if hasattr(self, "dataset_filter_edit"):
                self.dataset_filter_edit.blockSignals(True)
                self.dataset_filter_edit.clear()
                self.dataset_filter_edit.blockSignals(False)

            with qt_tools.busy_progress(
                self.main_widget,
                title="Connecting",
                label="Connecting to server and fetching dataset list...",
            ):
                self.datasets = self._keep_2d_datasets(
                    nnunet_service.get_dataset_json_list(self.get_server_url(), 5)
                )

            self._set_connection_ui_state(True)
            self._set_server_command_buttons_enabled(True)

            if not self.datasets:
                self.dataset_dropdown.addItem("No datasets available")
                self.details_label.setText("<b>Error:</b> No datasets could be loaded.")
                self._current_datast = None
                self._active_dataset_id = None
                self._clear_dataset_views()
                self._update_dataset_selection_required_style()
                return

            self._active_dataset_id = None
            self._current_datast = None
            self._populate_dataset_dropdown(preferred_dataset_id=None)
            # Ensure nothing is pre-selected after connect.
            self.dataset_dropdown.blockSignals(True)
            self.dataset_dropdown.setCurrentIndex(-1)
            self.dataset_dropdown.blockSignals(False)
            self.details_label.setText("<b>Select a dataset.</b>")
            self._clear_dataset_views()
            self._update_dataset_selection_required_style()
            self.log_message.emit("INFO", f"Connected to {selected_url}")

        except nnunet_service.ServerError as e:
            self.show_msgbox_error(title="Error", msg=f"Server error: {e}", parent=self.main_widget)
            self.disconnect_from_server(clear_viewer=False)
        except requests.exceptions.RequestException as e:
            self.show_msgbox_error(title="Error", msg=f"Request failed: {e}", parent=self.main_widget)
            self.disconnect_from_server(clear_viewer=False)
        finally:
            self.dataset_dropdown.blockSignals(False)
            self._update_dataset_selection_required_style()

    def disconnect_from_server_clicked(self):
        self.disconnect_from_server(clear_viewer=True)

    def disconnect_from_server(self, clear_viewer=True):
        """Sign out and clear server UI lists.

        Viewer image/labels are kept by default (``on_server_disconnected`` only
        detaches the open-case link) so content can be posted to another
        server/dataset after reconnecting.
        """
        nnunet_service.clear_auth_session()

        self.datasets = []
        self._current_datast = None
        self._active_dataset_id = None
        self.plan_preprocess_job_id = None

        dropdown = getattr(self, "dataset_dropdown", None)
        if dropdown is not None:
            dropdown.blockSignals(True)
            try:
                dropdown.clear()
                dropdown.setCurrentIndex(-1)
            finally:
                dropdown.blockSignals(False)

        filter_edit = getattr(self, "dataset_filter_edit", None)
        if filter_edit is not None:
            filter_edit.blockSignals(True)
            filter_edit.clear()
            filter_edit.blockSignals(False)

        details = getattr(self, "details_label", None)
        if details is not None:
            details.setText("Dataset details will appear here.")

        self._clear_all_server_data_views()
        self._set_server_command_buttons_enabled(False)
        self._set_connection_ui_state(False)
        self._update_auth_status_label()
        self._update_train_role_tabs_visibility()
        self._update_dataset_selection_required_style()

        if clear_viewer:
            callback = getattr(self, "on_server_disconnected", None)
            if callable(callback):
                try:
                    callback()
                except Exception as e:
                    print(f"on_server_disconnected failed: {e}")

        self.log_message.emit("INFO", "Disconnected from nnU-Net server.")

    def get_dataset_image_list(self, dataset_id):
        """Fetch dataset list from nnUNet server."""
        try:
            response_data = nnunet_service.get_dataset_json_list(self.get_server_url(), dataset_id)
            print(f"response_data={response_data}")
            return response_data
        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
        return []  # Return an empty list in case of failure
    
    def get_selected_dataset(self):
        return self._current_datast
    
    def update_train_test_prediction_lists(self):
        print("updating train/test/prediction lists")
        self._on_dataset_selected()


    def _clear_dataset_views(self):
        try:
            self.train_image_list_widget.set_dataset("", [])
            self.test_image_list_widget.set_dataset("", [])
            if hasattr(self, "predictions_list_widget"):
                self.predictions_list_widget.set_dataset("", [])
        except Exception as e:
            print(f"_clear_dataset_views: {e}")

    def _clear_all_server_data_views(self):
        """Clear datasets, image lists, predictions, preprocess/train UI from this server."""
        self._clear_dataset_views()

        for name in ("preprocessed_files_list", "training_log_files_list"):
            widget = getattr(self, name, None)
            if widget is not None:
                try:
                    widget.clear()
                except Exception:
                    pass

        combo = getattr(self, "training_model_folder_combo", None)
        if combo is not None:
            try:
                combo.clear()
                combo.setEnabled(False)
            except Exception:
                pass

        for name, default in (
            ("worker_status_label", "Worker Status: Not started"),
            ("train_status_label", "Training Status: Not started"),
        ):
            label = getattr(self, name, None)
            if label is None:
                continue
            try:
                if hasattr(label, "setPlainText"):
                    label.setPlainText(default)
                elif hasattr(label, "setText"):
                    label.setText(default)
            except Exception:
                pass

    def _update_dataset_selection_required_style(self):
        """Light-red border when datasets exist but none is selected."""
        dropdown = getattr(self, "dataset_dropdown", None)
        if dropdown is None:
            return

        datasets = getattr(self, "datasets", None) or []
        needs_selection = (
            dropdown.isEnabled()
            and len(datasets) > 0
            and dropdown.count() > 0
            and self._selected_dataset() is None
        )
        if needs_selection:
            dropdown.setStyleSheet(
                "QComboBox {"
                " border: 2px solid #ef9a9a;"
                " border-radius: 3px;"
                " padding: 2px 4px;"
                " background-color: #fff8f8;"
                "}"
                "QComboBox:hover, QComboBox:focus {"
                " border: 2px solid #e57373;"
                "}"
            )
            dropdown.setToolTip("Select a dataset to continue.")
        else:
            dropdown.setStyleSheet("")
            dropdown.setToolTip("")

    def _on_dataset_dropdown_changed(self, dataset_index):
        """User changed the dataset dropdown; confirm unsaved work first."""
        selected = self._selected_dataset()
        selected_id = selected.get("id") if selected else None
        if selected_id == getattr(self, "_active_dataset_id", None):
            return

        callback = getattr(self, "before_dataset_change", None)
        if callable(callback):
            try:
                allowed = callback()
            except Exception as e:
                print(f"before_dataset_change failed: {e}")
                allowed = False
            if not allowed:
                self.dataset_dropdown.blockSignals(True)
                revert = self._combo_index_for_dataset_id(self._active_dataset_id)
                self.dataset_dropdown.setCurrentIndex(revert)
                self.dataset_dropdown.blockSignals(False)
                self._update_dataset_selection_required_style()
                return

        self._active_dataset_id = selected_id
        self._on_dataset_selected()
        self._update_dataset_selection_required_style()

    def _on_dataset_details_toggled(self, expanded):
        """Expand/collapse the dataset.json text box."""
        self.details_toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.details_label.setVisible(expanded)
        if expanded:
            self.details_label.setMaximumHeight(220)
            self.details_label.setMinimumHeight(120)
        else:
            self.details_label.setMinimumHeight(0)
            self.details_label.setMaximumHeight(0)

    def _on_dataset_selected(self, dataset_index=None):
        """Triggered when the user selects a dataset.

        ``dataset_index`` is ignored (kept for call-site compatibility); the
        current combo selection / active dataset id is used instead.
        """
        dataset = self._selected_dataset()
        if dataset is None and self._active_dataset_id:
            for candidate in self.datasets or []:
                if candidate.get("id") == self._active_dataset_id:
                    dataset = candidate
                    break

        if not dataset:
            self._active_dataset_id = None
            self._current_datast = None
            self.details_label.setText("<b>Select a dataset.</b>")
            self._clear_dataset_views()
            return

        self._active_dataset_id = dataset.get("id")
        dataset = dataset.copy()
        self._current_datast = dataset

        details_json = json.dumps(dataset, indent=4)
        self.details_label.setHtml(f"<pre>{details_json}</pre>")

        try:
            dataset_id = dataset.get("id")
            if not dataset_id:
                print("Missing dataset ID")
                return

            with qt_tools.busy_progress(
                self.main_widget,
                title="Loading Dataset",
                label=f"Fetching image list for {dataset_id}...",
            ):
                req_list = nnunet_service.get_dataset_image_name_list(self.get_server_url(), dataset_id)
                print(f"response_data={req_list}")

                qt_tools.update_busy_progress(label="Loading train image list...")
                self.train_image_list_widget.set_dataset(
                    dataset_id,
                    req_list["train_images"],
                    self.get_server_url(),
                    label_list=req_list.get("train_labels") or [],
                    label_status=req_list.get("train_label_status"),
                )

                qt_tools.update_busy_progress(label="Loading test image list...")
                self.test_image_list_widget.set_dataset(
                    dataset_id,
                    req_list["test_images"],
                    self.get_server_url(),
                    label_list=req_list.get("test_labels") or [],
                    label_status=req_list.get("test_label_status"),
                )

                qt_tools.update_busy_progress(label="Loading predictions list...")
                pred_list = nnunet_service.get_prediction_list(self.get_server_url(), dataset_id)
                if pred_list is not None and isinstance(pred_list, list):
                    print(f"response_data={pred_list}")
                    self.predictions_list_widget.set_dataset(dataset_id, pred_list)
                else:
                    self.predictions_list_widget.set_dataset(dataset_id, [])

                try:
                    self.refresh_preprocessed_files_list()
                except Exception as e:
                    print(f"Error refreshing preprocessed files list: {e}")

                try:
                    self.refresh_training_model_folders()
                    if (hasattr(self, 'training_model_folder_combo') and
                            self.training_model_folder_combo.count() > 0 and
                            self.training_model_folder_combo.isEnabled()):
                        current_text = self.training_model_folder_combo.currentText()
                        if (not current_text or
                                current_text.startswith("Error:") or
                                current_text.startswith("No model") or
                                current_text.startswith("Request failed")):
                            self.training_model_folder_combo.setCurrentIndex(0)
                            current_text = self.training_model_folder_combo.currentText()
                        if (current_text and
                                not current_text.startswith("Error:") and
                                not current_text.startswith("No model") and
                                not current_text.startswith("Request failed")):
                            self.refresh_training_log_files_list()
                except Exception as e:
                    print(f"Error refreshing training model folders/log files: {e}")

        except nnunet_service.ServerError as e:
            print(f"Server error: {e}")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
    def load_state(self, data_dict, data_dir, aux_data):
        pass

    def save_state(self,data_dict, data_dir):
        pass

    def reset_modified(self):
        pass

    def clear(self):
        pass 

    def modified(self):
        return False
