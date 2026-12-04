"""Keycloak login dialog for the nnU-Net server."""

from __future__ import annotations

import webbrowser

from PyQt5.QtCore import Qt, QSettings, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from config import default_registration_url


class NnUNetLoginDialog(QDialog):
    """Modal email/password login with a Register link."""

    def __init__(
        self,
        server_url: str,
        registration_url: str = "",
        parent=None,
        initial_email: str = "",
    ):
        super().__init__(parent)
        self.server_url = server_url
        self.registration_url = registration_url
        self._login_result = None

        self.setWindowTitle("nnU-Net Server Login")
        self.setModal(True)
        self.setMinimumWidth(380)
        import qt_tools
        qt_tools.persist_widget_geometry(self, "nnunet_login")

        layout = QVBoxLayout(self)

        info = QLabel(
            "Sign in with your myphysics account to connect to the nnU-Net server."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        form = QFormLayout()
        self.email_edit = QLineEdit()
        self.email_edit.setPlaceholderText("you@example.com")
        if initial_email:
            self.email_edit.setText(initial_email)
        form.addRow("Email:", self.email_edit)

        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.setPlaceholderText("Password")
        form.addRow("Password:", self.password_edit)
        layout.addLayout(form)

        # Use explicit roles so macOS button order is Cancel | Login, and force
        # Login to be the only default/autoDefault button (Enter must not Cancel).
        buttons = QDialogButtonBox()
        self._login_button = buttons.addButton("Login", QDialogButtonBox.AcceptRole)
        self._cancel_button = buttons.addButton("Cancel", QDialogButtonBox.RejectRole)
        self._login_button.setDefault(True)
        self._login_button.setAutoDefault(True)
        self._cancel_button.setDefault(False)
        self._cancel_button.setAutoDefault(False)
        buttons.accepted.connect(self._on_login_clicked)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        # Registration at the bottom; never autoDefault so Enter logs in, not Register.
        reg_row = QHBoxLayout()
        reg_label = QLabel("Don't have an account?")
        self.register_button = QPushButton("Register")
        self.register_button.setFlat(True)
        self.register_button.setAutoDefault(False)
        self.register_button.setDefault(False)
        self.register_button.setCursor(Qt.PointingHandCursor)
        self.register_button.setStyleSheet("QPushButton { color: #1565c0; text-align: left; }")
        self.register_button.setToolTip(
            "Open the myphysics sign-in page in your browser, then choose Register"
        )
        self.register_button.clicked.connect(self._on_register_clicked)
        if not registration_url:
            self.register_button.setEnabled(False)
            self.register_button.setToolTip("Registration URL is not configured")
        reg_row.addWidget(reg_label)
        reg_row.addWidget(self.register_button)
        reg_row.addStretch(1)
        layout.addLayout(reg_row)

        # Same account-console page as Register. Keycloak's sign-in screen
        # has Forgot Password; a direct reset URL needs an auth session and PKCE.
        forgot_row = QHBoxLayout()
        forgot_label = QLabel("Forgot your password?")
        self.forgot_password_button = QPushButton("Forgot Password")
        self.forgot_password_button.setFlat(True)
        self.forgot_password_button.setAutoDefault(False)
        self.forgot_password_button.setDefault(False)
        self.forgot_password_button.setCursor(Qt.PointingHandCursor)
        self.forgot_password_button.setStyleSheet(
            "QPushButton { color: #1565c0; text-align: left; }"
        )
        self.forgot_password_button.setToolTip(
            "Open the myphysics sign-in page in your browser, then choose Forgot Password"
        )
        self.forgot_password_button.clicked.connect(self._on_forgot_password_clicked)
        if not registration_url:
            self.forgot_password_button.setEnabled(False)
            self.forgot_password_button.setToolTip("Registration URL is not configured")
        forgot_row.addWidget(forgot_label)
        forgot_row.addWidget(self.forgot_password_button)
        forgot_row.addStretch(1)
        layout.addLayout(forgot_row)

        self.email_edit.returnPressed.connect(self.password_edit.setFocus)
        # Do not also connect password returnPressed -> login. Login is the
        # dialog default button, so Enter already fires accepted once; wiring
        # both caused a second attempt after the error QMessageBox nested loop.
        self._login_in_progress = False

    def login_result(self):
        return self._login_result

    def _on_register_clicked(self):
        url = self.registration_url
        if not url:
            QMessageBox.information(
                self,
                "Registration",
                "No registration URL is configured.\n"
                "Ask an administrator to create your account.",
            )
            return
        QMessageBox.information(
            self,
            "Register",
            "Your browser will open the myphysics sign-in page.\n\n"
            "Click Register on that page, verify your email, then return "
            "here and log in with your new email and password.",
        )
        self._open_url(url)

    def _on_forgot_password_clicked(self):
        url = self.registration_url
        if not url:
            QMessageBox.information(
                self,
                "Forgot Password",
                "No sign-in URL is configured.\n"
                "Ask an administrator to reset your password.",
            )
            return
        QMessageBox.information(
            self,
            "Forgot Password",
            "Your browser will open the myphysics sign-in page.\n\n"
            "Click Forgot Password on that page and follow the email "
            "instructions. Then return here and log in with your new password.",
        )
        self._open_url(url)

    def _open_url(self, url: str):
        ok = QDesktopServices.openUrl(QUrl(url))
        if not ok:
            webbrowser.open(url)

    def _clear_login_in_progress(self):
        self._login_in_progress = False

    def _on_login_clicked(self):
        import nnunet_service
        import qt_tools

        # Guard against re-entrancy (Enter / default-button / processEvents).
        if getattr(self, "_login_in_progress", False):
            return
        self._login_in_progress = True
        try:
            email = self.email_edit.text().strip()
            password = self.password_edit.text()
            if not email or not password:
                QMessageBox.warning(self, "Login", "Enter both email and password.")
                return

            try:
                with qt_tools.busy_progress(
                    self,
                    title="Login",
                    label="Signing in...",
                ):
                    result = nnunet_service.login(self.server_url, email, password)
            except Exception as e:
                QMessageBox.critical(self, "Login Failed", str(e))
                return

            self._login_result = result
            # Remember last email for convenience
            settings = QSettings("vtk_image_labeler_2d", "nnunet")
            settings.setValue("last_login_email", email)
            self.accept()
        finally:
            # Defer clear so a second accepted/click in this event cycle is ignored.
            QTimer.singleShot(0, self._clear_login_in_progress)
