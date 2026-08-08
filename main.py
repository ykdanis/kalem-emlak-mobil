import flet as ft
import os
import sqlite3
import hashlib
import secrets
from pathlib import Path

from admin_panel import build_admin_panel
from employee_panel import build_employee_panel
from sekreter_panel import build_sekreter_panel
from brandaci_panel import build_brandaci_panel
from security import (
    initialize_security_database,
    get_lock_remaining_seconds,
    record_login_attempt,
    log_event,
)


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "kalem_emlak.db"


def initialize_auth_database() -> None:
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                email TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS employee_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                email TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        employee_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(employee_accounts)"
            ).fetchall()
        }
        if "position" not in employee_columns:
            connection.execute(
                """
                ALTER TABLE employee_accounts
                ADD COLUMN position TEXT NOT NULL DEFAULT 'Kiralık Danışmanı'
                """
            )

        connection.commit()


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(32)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        200_000,
    )

    return password_hash.hex(), salt.hex()


def verify_password(
    password: str,
    stored_hash: str,
    stored_salt: str,
) -> bool:
    calculated_hash, _ = hash_password(password, stored_salt)

    return secrets.compare_digest(
        calculated_hash,
        stored_hash,
    )


def admin_count() -> int:
    with sqlite3.connect(DB_PATH) as connection:
        return connection.execute(
            "SELECT COUNT(*) FROM admins"
        ).fetchone()[0]


def create_admin(
    full_name: str,
    username: str,
    email: str,
    phone: str,
    password: str,
) -> None:
    password_hash, password_salt = hash_password(password)

    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            INSERT INTO admins (
                full_name,
                username,
                email,
                phone,
                password_hash,
                password_salt
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                full_name,
                username,
                email,
                phone,
                password_hash,
                password_salt,
            ),
        )
        connection.commit()


def authenticate_admin(
    username: str,
    password: str,
) -> dict | None:
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row

        admin = connection.execute(
            """
            SELECT
                id,
                full_name,
                username,
                email,
                phone,
                password_hash,
                password_salt,
                is_active
            FROM admins
            WHERE username = ?
            """,
            (username,),
        ).fetchone()

    if admin is None:
        return None

    admin_data = dict(admin)

    if not bool(admin_data["is_active"]):
        return None

    if not verify_password(
        password,
        admin_data["password_hash"],
        admin_data["password_salt"],
    ):
        return None

    admin_data.pop("password_hash", None)
    admin_data.pop("password_salt", None)

    return admin_data


def authenticate_employee(
    username: str,
    password: str,
) -> dict | None:
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row

        row = connection.execute(
            """
            SELECT
                id,
                full_name,
                username,
                email,
                phone,
                position,
                password_hash,
                password_salt,
                is_active
            FROM employee_accounts
            WHERE username = ?
            """,
            (username,),
        ).fetchone()

    if row is None:
        return None

    employee = dict(row)

    if not bool(employee["is_active"]):
        return None

    if not verify_password(
        password,
        employee["password_hash"],
        employee["password_salt"],
    ):
        return None

    employee.pop("password_hash", None)
    employee.pop("password_salt", None)

    return employee


async def main(page: ft.Page):
    initialize_auth_database()
    initialize_security_database()

    page.title = "Kalem Emlak - Giriş"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.bgcolor = ft.Colors.GREY_100
    page.padding = 0
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.window_width = 420
    page.window_height = 720

    current_role = {"value": "admin"}

    role_title = ft.Text(
        "Yönetici Girişi",
        size=16,
        weight=ft.FontWeight.BOLD,
        color=ft.Colors.BLUE_GREY_800,
    )

    username_input = ft.TextField(
        label="Kullanıcı Adı",
        prefix_icon=ft.Icons.PERSON,
        border_color=ft.Colors.BLUE_700,
        focused_border_color=ft.Colors.BLUE_900,
        autofocus=True,
    )

    password_input = ft.TextField(
        label="Şifre",
        prefix_icon=ft.Icons.LOCK,
        password=True,
        can_reveal_password=True,
        border_color=ft.Colors.BLUE_700,
        focused_border_color=ft.Colors.BLUE_900,
    )

    def show_message(
        message: str,
        color=ft.Colors.BLUE_700,
    ) -> None:
        page.show_dialog(
            ft.SnackBar(
                content=ft.Text(
                    message,
                    color=ft.Colors.WHITE,
                ),
                bgcolor=color,
            )
        )

    async def open_create_admin_dialog(e):
        full_name_input = ft.TextField(
            label="Ad Soyad",
            prefix_icon=ft.Icons.BADGE,
            autofocus=True,
        )

        new_username_input = ft.TextField(
            label="Kullanıcı Adı",
            prefix_icon=ft.Icons.ACCOUNT_CIRCLE,
        )

        email_input = ft.TextField(
            label="E-posta",
            prefix_icon=ft.Icons.EMAIL,
            keyboard_type=ft.KeyboardType.EMAIL,
        )

        phone_input = ft.TextField(
            label="Telefon",
            prefix_icon=ft.Icons.PHONE,
            keyboard_type=ft.KeyboardType.PHONE,
        )

        new_password_input = ft.TextField(
            label="Şifre",
            prefix_icon=ft.Icons.LOCK,
            password=True,
            can_reveal_password=True,
        )

        password_repeat_input = ft.TextField(
            label="Şifre Tekrar",
            prefix_icon=ft.Icons.LOCK_RESET,
            password=True,
            can_reveal_password=True,
        )

        async def close_dialog(event):
            page.pop_dialog()

        async def save_admin(event):
            full_name = (full_name_input.value or "").strip()
            username = (new_username_input.value or "").strip()
            email = (email_input.value or "").strip()
            phone = (phone_input.value or "").strip()
            password = new_password_input.value or ""
            password_repeat = password_repeat_input.value or ""

            if not full_name:
                show_message(
                    "Ad soyad alanı zorunludur.",
                    ft.Colors.RED_700,
                )
                return

            if len(username) < 3:
                show_message(
                    "Kullanıcı adı en az 3 karakter olmalıdır.",
                    ft.Colors.RED_700,
                )
                return

            if len(password) < 6:
                show_message(
                    "Şifre en az 6 karakter olmalıdır.",
                    ft.Colors.RED_700,
                )
                return

            if password != password_repeat:
                show_message(
                    "Şifreler birbiriyle aynı değil.",
                    ft.Colors.RED_700,
                )
                return

            try:
                create_admin(
                    full_name,
                    username,
                    email,
                    phone,
                    password,
                )
            except sqlite3.IntegrityError:
                show_message(
                    "Bu kullanıcı adı zaten kullanılıyor.",
                    ft.Colors.RED_700,
                )
                return
            except sqlite3.Error as error:
                show_message(
                    f"Veritabanı hatası: {error}",
                    ft.Colors.RED_700,
                )
                return

            username_input.value = username
            password_input.value = ""

            page.pop_dialog()
            page.update()

            show_message(
                "Yönetici hesabı oluşturuldu. Şimdi giriş yapabilirsiniz.",
                ft.Colors.GREEN_700,
            )

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Yeni Yönetici Oluştur"),
            content=ft.Container(
                content=ft.Column(
                    controls=[
                        full_name_input,
                        new_username_input,
                        email_input,
                        phone_input,
                        new_password_input,
                        password_repeat_input,
                        ft.Container(
                            content=ft.Row(
                                controls=[
                                    ft.Icon(
                                        ft.Icons.SECURITY,
                                        color=ft.Colors.BLUE_700,
                                    ),
                                    ft.Text(
                                        "Şifre güvenli şekilde şifrelenerek kaydedilir.",
                                        size=12,
                                        color=ft.Colors.BLUE_GREY_700,
                                        expand=True,
                                    ),
                                ],
                            ),
                            bgcolor=ft.Colors.BLUE_50,
                            padding=10,
                            border_radius=8,
                        ),
                    ],
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=12,
                ),
                width=500,
                height=500,
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("İptal"),
                    on_click=close_dialog,
                ),
                ft.Button(
                    content=ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.PERSON_ADD,
                                color=ft.Colors.WHITE,
                            ),
                            ft.Text(
                                "Yönetici Oluştur",
                                color=ft.Colors.WHITE,
                                weight=ft.FontWeight.BOLD,
                            ),
                        ],
                        tight=True,
                    ),
                    bgcolor=ft.Colors.GREEN_700,
                    on_click=save_admin,
                ),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )

        page.show_dialog(dialog)

    async def login_click(e):
        username = (username_input.value or "").strip()
        password = password_input.value or ""

        if not username or not password:
            show_message(
                "Kullanıcı adı ve şifreyi girin.",
                ft.Colors.RED_700,
            )
            return

        remaining_seconds = get_lock_remaining_seconds(
            username,
            current_role["value"],
        )

        if remaining_seconds > 0:
            remaining_minutes = max(1, (remaining_seconds + 59) // 60)
            show_message(
                f"Bu hesap geçici olarak kilitli. "
                f"Yaklaşık {remaining_minutes} dakika sonra tekrar deneyin.",
                ft.Colors.RED_700,
            )
            return

        try:
            account = (
                authenticate_admin(username, password)
                if current_role["value"] == "admin"
                else authenticate_employee(username, password)
            )
        except sqlite3.Error as error:
            show_message(
                f"Veritabanı hatası: {error}",
                ft.Colors.RED_700,
            )
            return

        if account is None:
            record_login_attempt(
                username,
                current_role["value"],
                False,
            )
            log_event(
                None,
                username,
                current_role["value"],
                "Başarısız giriş denemesi",
                "Oturum",
                details="Kullanıcı adı veya şifre hatalı.",
            )
            show_message(
                "Kullanıcı adı veya şifre hatalı. "
                "5 başarısız denemede hesap 30 dakika kilitlenir.",
                ft.Colors.RED_700,
            )
            return

        role_name = (
            "Yönetici"
            if current_role["value"] == "admin"
            else "Çalışan"
        )

        record_login_attempt(
            username,
            current_role["value"],
            True,
        )
        log_event(
            account["id"],
            account["full_name"],
            current_role["value"],
            "Başarılı giriş",
            "Oturum",
        )

        page.data = {
            "user_id": account["id"],
            "user_name": account["full_name"],
            "user_username": account["username"],
            "user_email": account["email"],
            "user_phone": account["phone"],
            "user_position": account.get("position", ""),
            "user_role": current_role["value"],
            "user_role_name": role_name,
        }

        page.clean()

        if current_role["value"] == "employee":
            position = account.get("position", "")
            if position == "Brandacı":
                await build_brandaci_panel(page)
            elif position == "Sekreter":
                await build_sekreter_panel(page)
            else:
                await build_employee_panel(page)
        else:
            await build_admin_panel(page)

    async def role_changed(e):
        current_role["value"] = e.control.value

        if current_role["value"] == "admin":
            role_title.value = "Yönetici Girişi"
            login_button_text.value = "Yönetici Girişi"
            login_button_icon.name = ft.Icons.ADMIN_PANEL_SETTINGS
            create_admin_button.visible = True
        else:
            role_title.value = "Çalışan Girişi"
            login_button_text.value = "Çalışan Girişi"
            login_button_icon.name = ft.Icons.BADGE
            create_admin_button.visible = False

        username_input.value = ""
        password_input.value = ""
        page.update()

    password_input.on_submit = login_click

    login_button_icon = ft.Icon(
        ft.Icons.ADMIN_PANEL_SETTINGS,
        color=ft.Colors.WHITE,
    )
    login_button_text = ft.Text(
        "Yönetici Girişi",
        color=ft.Colors.WHITE,
        weight=ft.FontWeight.BOLD,
    )

    login_button = ft.Button(
        content=ft.Row(
            controls=[
                login_button_icon,
                login_button_text,
            ],
            alignment=ft.MainAxisAlignment.CENTER,
        ),
        bgcolor=ft.Colors.BLUE_700,
        on_click=login_click,
        width=300,
        height=50,
    )

    create_admin_button = ft.TextButton(
        content=ft.Row(
            controls=[
                ft.Icon(ft.Icons.PERSON_ADD),
                ft.Text("Yeni Yönetici Oluştur"),
            ],
            tight=True,
        ),
        on_click=open_create_admin_dialog,
    )



    login_card = ft.Card(
        content=ft.Container(
            content=ft.Column(
                controls=[
                    ft.Container(
                        content=ft.Image(
                            src="kalem_logo_v2.png",
                            width=190,
                            height=105,
                            fit="contain",
                        ),
                        width=220,
                        height=120,
                        alignment=ft.Alignment.CENTER,
                    ),
                    ft.Text(
                        "KALEM EMLAK",
                        size=24,
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.BLUE_GREY_900,
                    ),
                    ft.Text(
                        "Yönetici ve Çalışan Giriş Paneli",
                        size=14,
                        color=ft.Colors.GREY_600,
                    ),
                    ft.Divider(height=10, color=ft.Colors.TRANSPARENT),
                    role_title,
                    ft.RadioGroup(
                        value="admin",
                        on_change=role_changed,
                        content=ft.Row(
                            controls=[
                                ft.Radio(
                                    value="admin",
                                    label="Yönetici",
                                ),
                                ft.Radio(
                                    value="employee",
                                    label="Çalışan",
                                ),
                            ],
                            alignment=ft.MainAxisAlignment.CENTER,
                            spacing=24,
                        ),
                    ),
                    ft.Divider(height=10, color=ft.Colors.TRANSPARENT),
                    username_input,
                    password_input,
                    ft.Divider(height=8, color=ft.Colors.TRANSPARENT),
                    login_button,
                    ft.Divider(height=4, color=ft.Colors.TRANSPARENT),
                    create_admin_button,
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=10,
            ),
            padding=28,
            width=370,
        ),
        elevation=10,
    )

    page.add(login_card)

    if admin_count() == 0:
        show_message(
            "İlk kullanım için bir yönetici hesabı oluşturun.",
            ft.Colors.ORANGE_700,
        )


if __name__ == "__main__":
    ft.run(
        main,
        view=ft.AppView.WEB_BROWSER,
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "10000")),
        assets_dir="assets",
    )
