import flet as ft

try:
    import flet_map as ftm
except ImportError:
    ftm = None
import sqlite3
import os
import shutil
import csv
import hashlib
import secrets
import tkinter as tk
from tkinter import filedialog
import json
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from security import (
    initialize_security_database,
    log_event,
    load_audit_logs,
    load_customer_view_summary,
    load_customer_view_details,
)


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "kalem_emlak.db"
DOCUMENTS_DIR = BASE_DIR / "dokumanlar"
DOCUMENTS_DIR.mkdir(exist_ok=True)


def initialize_database():
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL DEFAULT '',
                property_type TEXT NOT NULL,
                budget TEXT NOT NULL DEFAULT '',
                district TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Aktif',
                note TEXT NOT NULL DEFAULT '',
                favorite INTEGER NOT NULL DEFAULT 0
            )
            """
        )

        customer_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(customers)"
            ).fetchall()
        }

        if "favorite" not in customer_columns:
            connection.execute(
                """
                ALTER TABLE customers
                ADD COLUMN favorite INTEGER NOT NULL DEFAULT 0
                """
            )

        if "interested_employee_id" not in customer_columns:
            connection.execute(
                """
                ALTER TABLE customers
                ADD COLUMN interested_employee_id INTEGER
                """
            )

        if "customer_category" not in customer_columns:
            connection.execute(
                """
                ALTER TABLE customers
                ADD COLUMN customer_category TEXT NOT NULL DEFAULT 'Yeni'
                """
            )

            # Eski "Potansiyel" durumundaki müşterileri yeni nitelik sistemine taşı.
            connection.execute(
                """
                UPDATE customers
                SET customer_category = 'Potansiyelli'
                WHERE status = 'Potansiyel'
                """
            )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS properties (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                listing_type TEXT NOT NULL,
                property_type TEXT NOT NULL,
                price TEXT NOT NULL DEFAULT '',
                square_meter TEXT NOT NULL DEFAULT '',
                district TEXT NOT NULL DEFAULT '',
                address TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Aktif',
                note TEXT NOT NULL DEFAULT '',
                latitude REAL,
                longitude REAL
            )
            """
        )

        property_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(properties)"
            ).fetchall()
        }

        if "latitude" not in property_columns:
            connection.execute(
                """
                ALTER TABLE properties
                ADD COLUMN latitude REAL
                """
            )

        if "longitude" not in property_columns:
            connection.execute(
                """
                ALTER TABLE properties
                ADD COLUMN longitude REAL
                """
            )

        if "assigned_employee_id" not in property_columns:
            connection.execute(
                """
                ALTER TABLE properties
                ADD COLUMN assigned_employee_id INTEGER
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
                position TEXT NOT NULL DEFAULT 'Kiralık Danışmanı',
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

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS app_migrations (
                migration_key TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        cleanup_applied = connection.execute(
            """
            SELECT 1
            FROM app_migrations
            WHERE migration_key = 'remove_demo_data_v1'
            """
        ).fetchone()

        if cleanup_applied is None:
            connection.execute(
                """
                DELETE FROM customers
                WHERE
                    (name = 'Ahmet Yılmaz' AND phone = '0555 111 22 33')
                    OR
                    (name = 'Ayşe Demir' AND phone = '0555 777 88 99')
                """
            )

            connection.execute(
                """
                DELETE FROM properties
                WHERE
                    title = 'Kadıköy Merkezi Dükkan'
                    OR title = 'Beşiktaş Kiralık Ofis'
                """
            )

            connection.execute(
                """
                INSERT INTO app_migrations (migration_key)
                VALUES ('remove_demo_data_v1')
                """
            )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer TEXT NOT NULL,
                phone TEXT NOT NULL DEFAULT '',
                date TEXT NOT NULL,
                time TEXT NOT NULL,
                property_name TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Bekliyor',
                assigned_employee_id INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS banners (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                property_name TEXT NOT NULL,
                banner_type TEXT NOT NULL,
                install_date TEXT NOT NULL DEFAULT '',
                remove_date TEXT NOT NULL DEFAULT '',
                responsible_employee TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Asılı',
                location_note TEXT NOT NULL DEFAULT '',
                photo_path TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                document_type TEXT NOT NULL,
                related_to TEXT NOT NULL DEFAULT '',
                file_path TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                document_date TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        connection.commit()


def load_customers():
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row

        rows = connection.execute(
            """
            SELECT
                customers.id,
                customers.name,
                customers.phone,
                customers.email,
                customers.property_type,
                customers.budget,
                customers.district,
                customers.status,
                customers.note,
                customers.favorite,
                customers.customer_category,
                customers.interested_employee_id,
                employee_accounts.full_name AS interested_employee_name
            FROM customers
            LEFT JOIN employee_accounts
                ON employee_accounts.id = customers.interested_employee_id
            ORDER BY customers.name COLLATE NOCASE
            """
        ).fetchall()

    return [dict(row) for row in rows]


def insert_customer(customer_data):
    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            """
            INSERT INTO customers (
                name,
                phone,
                email,
                property_type,
                budget,
                district,
                status,
                note,
                interested_employee_id,
                customer_category
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                customer_data["name"],
                customer_data["phone"],
                customer_data["email"],
                customer_data["property_type"],
                customer_data["budget"],
                customer_data["district"],
                customer_data["status"],
                customer_data["note"],
                customer_data["interested_employee_id"],
                customer_data["customer_category"],
            ),
        )
        connection.commit()
        return cursor.lastrowid


def update_customer(customer_id, customer_data):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            UPDATE customers
            SET
                name = ?,
                phone = ?,
                email = ?,
                property_type = ?,
                budget = ?,
                district = ?,
                status = ?,
                note = ?,
                interested_employee_id = ?,
                customer_category = ?
            WHERE id = ?
            """,
            (
                customer_data["name"],
                customer_data["phone"],
                customer_data["email"],
                customer_data["property_type"],
                customer_data["budget"],
                customer_data["district"],
                customer_data["status"],
                customer_data["note"],
                customer_data["interested_employee_id"],
                customer_data["customer_category"],
                customer_id,
            ),
        )
        connection.commit()


def delete_customer_from_database(customer_id):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            "DELETE FROM customers WHERE id = ?",
            (customer_id,),
        )
        connection.commit()


def set_customer_favorite(customer_id, is_favorite):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            UPDATE customers
            SET favorite = ?
            WHERE id = ?
            """,
            (
                1 if is_favorite else 0,
                customer_id,
            ),
        )
        connection.commit()


def load_properties():
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row

        rows = connection.execute(
            """
            SELECT
                properties.id,
                properties.title,
                properties.listing_type,
                properties.property_type,
                properties.price,
                properties.square_meter,
                properties.district,
                properties.address,
                properties.status,
                properties.note,
                properties.latitude,
                properties.longitude,
                properties.assigned_employee_id,
                employee_accounts.full_name AS assigned_employee_name
            FROM properties
            LEFT JOIN employee_accounts
                ON employee_accounts.id = properties.assigned_employee_id
            ORDER BY properties.title COLLATE NOCASE
            """
        ).fetchall()

    return [dict(row) for row in rows]


def insert_property(property_data):
    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            """
            INSERT INTO properties (
                title,
                listing_type,
                property_type,
                price,
                square_meter,
                district,
                address,
                status,
                note,
                latitude,
                longitude,
                assigned_employee_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                property_data["title"],
                property_data["listing_type"],
                property_data["property_type"],
                property_data["price"],
                property_data["square_meter"],
                property_data["district"],
                property_data["address"],
                property_data["status"],
                property_data["note"],
                property_data["latitude"],
                property_data["longitude"],
                property_data["assigned_employee_id"],
            ),
        )
        connection.commit()
        return cursor.lastrowid


def update_property(property_id, property_data):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            UPDATE properties
            SET
                title = ?,
                listing_type = ?,
                property_type = ?,
                price = ?,
                square_meter = ?,
                district = ?,
                address = ?,
                status = ?,
                note = ?,
                latitude = ?,
                longitude = ?,
                assigned_employee_id = ?
            WHERE id = ?
            """,
            (
                property_data["title"],
                property_data["listing_type"],
                property_data["property_type"],
                property_data["price"],
                property_data["square_meter"],
                property_data["district"],
                property_data["address"],
                property_data["status"],
                property_data["note"],
                property_data["latitude"],
                property_data["longitude"],
                property_data["assigned_employee_id"],
                property_id,
            ),
        )
        connection.commit()


def delete_property_from_database(property_id):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            "DELETE FROM properties WHERE id = ?",
            (property_id,),
        )
        connection.commit()


def load_banners():
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT
                id,
                property_name,
                banner_type,
                install_date,
                remove_date,
                responsible_employee,
                status,
                location_note,
                photo_path,
                note,
                created_at
            FROM banners
            ORDER BY id DESC
            """
        ).fetchall()

    return [dict(row) for row in rows]


def insert_banner(data):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            INSERT INTO banners (
                property_name,
                banner_type,
                install_date,
                remove_date,
                responsible_employee,
                status,
                location_note,
                photo_path,
                note
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["property_name"],
                data["banner_type"],
                data["install_date"],
                data["remove_date"],
                data["responsible_employee"],
                data["status"],
                data["location_note"],
                data["photo_path"],
                data["note"],
            ),
        )
        connection.commit()


def update_banner(banner_id, data):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            UPDATE banners
            SET
                property_name = ?,
                banner_type = ?,
                install_date = ?,
                remove_date = ?,
                responsible_employee = ?,
                status = ?,
                location_note = ?,
                photo_path = ?,
                note = ?
            WHERE id = ?
            """,
            (
                data["property_name"],
                data["banner_type"],
                data["install_date"],
                data["remove_date"],
                data["responsible_employee"],
                data["status"],
                data["location_note"],
                data["photo_path"],
                data["note"],
                banner_id,
            ),
        )
        connection.commit()


def delete_banner_from_database(banner_id):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            "DELETE FROM banners WHERE id = ?",
            (banner_id,),
        )
        connection.commit()


def load_documents():
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT id, title, document_type, related_to,
                   file_path, note, document_date, created_at
            FROM documents
            ORDER BY id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def insert_document(data):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            INSERT INTO documents (
                title, document_type, related_to,
                file_path, note, document_date
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                data["title"],
                data["document_type"],
                data["related_to"],
                data["file_path"],
                data["note"],
                data["document_date"],
            ),
        )
        connection.commit()


def update_document(document_id, data):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            UPDATE documents
            SET title = ?, document_type = ?, related_to = ?,
                file_path = ?, note = ?, document_date = ?
            WHERE id = ?
            """,
            (
                data["title"],
                data["document_type"],
                data["related_to"],
                data["file_path"],
                data["note"],
                data["document_date"],
                document_id,
            ),
        )
        connection.commit()


def delete_document_from_database(document_id):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            "DELETE FROM documents WHERE id = ?",
            (document_id,),
        )
        connection.commit()


def geocode_openstreetmap(address):
    """
    Açık adresi OpenStreetMap Nominatim üzerinden koordinata çevirir.
    """
    query = urllib.parse.urlencode(
        {
            "q": address,
            "format": "jsonv2",
            "limit": 1,
            "addressdetails": 1,
            "countrycodes": "tr",
        }
    )

    request = urllib.request.Request(
        f"https://nominatim.openstreetmap.org/search?{query}",
        headers={
            "User-Agent": "KalemEmlak/1.0 (admin-panel)",
            "Accept-Language": "tr",
        },
    )

    with urllib.request.urlopen(request, timeout=12) as response:
        results = json.loads(response.read().decode("utf-8"))

    if not results:
        return None

    result = results[0]
    address_data = result.get("address", {})

    return {
        "latitude": float(result["lat"]),
        "longitude": float(result["lon"]),
        "display_name": result.get("display_name", address),
        "district": (
            address_data.get("town")
            or address_data.get("city_district")
            or address_data.get("district")
            or address_data.get("county")
            or address_data.get("city")
            or ""
        ),
    }


def reverse_geocode_openstreetmap(latitude, longitude):
    """
    Haritadan seçilen koordinat için okunabilir adres döndürür.
    """
    query = urllib.parse.urlencode(
        {
            "lat": latitude,
            "lon": longitude,
            "format": "jsonv2",
            "addressdetails": 1,
        }
    )

    request = urllib.request.Request(
        f"https://nominatim.openstreetmap.org/reverse?{query}",
        headers={
            "User-Agent": "KalemEmlak/1.0 (admin-panel)",
            "Accept-Language": "tr",
        },
    )

    with urllib.request.urlopen(request, timeout=12) as response:
        result = json.loads(response.read().decode("utf-8"))

    address_data = result.get("address", {})

    return {
        "display_name": result.get("display_name", ""),
        "district": (
            address_data.get("town")
            or address_data.get("city_district")
            or address_data.get("district")
            or address_data.get("county")
            or address_data.get("city")
            or ""
        ),
    }


def hash_employee_password(password: str, salt_hex: str | None = None):
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(32)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        200_000,
    )

    return password_hash.hex(), salt.hex()


def load_employee_accounts():
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row

        rows = connection.execute(
            """
            SELECT
                id,
                full_name AS name,
                phone,
                email,
                position,
                username,
                CASE
                    WHEN is_active = 1 THEN 'Aktif'
                    ELSE 'Pasif'
                END AS status
            FROM employee_accounts
            ORDER BY full_name COLLATE NOCASE
            """
        ).fetchall()

    return [dict(row) for row in rows]


def insert_employee_account(data):
    password_hash, password_salt = hash_employee_password(
        data["password"]
    )

    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            INSERT INTO employee_accounts (
                full_name,
                username,
                email,
                phone,
                position,
                password_hash,
                password_salt,
                is_active
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["name"],
                data["username"],
                data["email"],
                data["phone"],
                data["position"],
                password_hash,
                password_salt,
                1 if data["status"] == "Aktif" else 0,
            ),
        )
        connection.commit()


def update_employee_account(employee_id, data):
    with sqlite3.connect(DB_PATH) as connection:
        if data["password"]:
            password_hash, password_salt = hash_employee_password(
                data["password"]
            )

            connection.execute(
                """
                UPDATE employee_accounts
                SET
                    full_name = ?,
                    username = ?,
                    email = ?,
                    phone = ?,
                    position = ?,
                    password_hash = ?,
                    password_salt = ?,
                    is_active = ?
                WHERE id = ?
                """,
                (
                    data["name"],
                    data["username"],
                    data["email"],
                    data["phone"],
                    data["position"],
                    password_hash,
                    password_salt,
                    1 if data["status"] == "Aktif" else 0,
                    employee_id,
                ),
            )
        else:
            connection.execute(
                """
                UPDATE employee_accounts
                SET
                    full_name = ?,
                    username = ?,
                    email = ?,
                    phone = ?,
                    position = ?,
                    is_active = ?
                WHERE id = ?
                """,
                (
                    data["name"],
                    data["username"],
                    data["email"],
                    data["phone"],
                    data["position"],
                    1 if data["status"] == "Aktif" else 0,
                    employee_id,
                ),
            )

        connection.commit()


def delete_employee_account(employee_id):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            "DELETE FROM employee_accounts WHERE id = ?",
            (employee_id,),
        )
        connection.commit()



def load_appointments():
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT a.id, a.customer, a.phone, a.date, a.time,
                   a.property_name AS property, a.note, a.status,
                   a.assigned_employee_id,
                   e.full_name AS assigned_employee_name
            FROM appointments a
            LEFT JOIN employee_accounts e ON e.id = a.assigned_employee_id
            ORDER BY a.id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def insert_appointment_db(data):
    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            """
            INSERT INTO appointments(
                customer, phone, date, time, property_name,
                note, status, assigned_employee_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["customer"], data["phone"], data["date"], data["time"],
                data["property"], data["note"], data["status"],
                data["assigned_employee_id"],
            ),
        )
        connection.commit()
        return cursor.lastrowid


def update_appointment_db(appointment_id, data):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            UPDATE appointments
            SET customer=?, phone=?, date=?, time=?, property_name=?,
                note=?, status=?, assigned_employee_id=?
            WHERE id=?
            """,
            (
                data["customer"], data["phone"], data["date"], data["time"],
                data["property"], data["note"], data["status"],
                data["assigned_employee_id"], appointment_id,
            ),
        )
        connection.commit()


def delete_appointment_db(appointment_id):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("DELETE FROM appointments WHERE id=?", (appointment_id,))
        connection.commit()


async def build_admin_panel(page: ft.Page):
    initialize_security_database()
    page.title = "Kalem Emlak - Yönetici Paneli"
    page.bgcolor = ft.Colors.GREY_100
    page.padding = 0

    user_data = page.data if isinstance(page.data, dict) else {}
    current_user_id = user_data.get("user_id")
    current_user_name = user_data.get("user_name", "Yönetici")
    current_user_role = user_data.get("user_role", "admin")

    # --------------------------------------------------
    # GEÇİCİ RANDEVU VERİLERİ
    # Uygulama kapanınca silinir.
    # Sonraki aşamada SQLite kullanacağız.
    # --------------------------------------------------

    appointments = load_appointments()

    # --------------------------------------------------
    # KALICI ÇALIŞAN VERİLERİ - SQLite
    # --------------------------------------------------

    # --------------------------------------------------
    # KALICI MÜŞTERİ VERİLERİ - SQLite
    # --------------------------------------------------

    initialize_database()
    employees = load_employee_accounts()
    customers = load_customers()
    customer_search_query = ""
    customer_category_filter = "Tümü"

    properties = load_properties()
    property_search_query = ""

    documents = load_documents()
    document_search_query = ""

    banners = load_banners()
    banner_search_query = ""

    now = datetime.now()
    selected_report_month = now.month
    selected_report_year = now.year

    page_user_data = page.data if isinstance(page.data, dict) else {}

    profile_data = {
        "name": page_user_data.get("user_name", "Kullanıcı"),
        "title": page_user_data.get("user_role_name", "Yönetici"),
        "phone": page_user_data.get("user_phone", ""),
        "email": page_user_data.get("user_email", ""),
        "username": page_user_data.get("user_username", ""),
        "photo_path": "",
    }

    selected_page = "Randevular"

    page_title = ft.Text(
        selected_page,
        size=22,
        weight=ft.FontWeight.BOLD,
        color=ft.Colors.BLUE_GREY_900,
    )

    content_area = ft.Column(
        controls=[],
        expand=True,
        scroll=ft.ScrollMode.AUTO,
    )

    # --------------------------------------------------
    # BİLDİRİM
    # --------------------------------------------------

    def show_message(message: str, color=ft.Colors.BLUE_700):
        snack_bar = ft.SnackBar(
            content=ft.Text(
                message,
                color=ft.Colors.WHITE,
            ),
            bgcolor=color,
        )

        page.show_dialog(snack_bar)

    # --------------------------------------------------
    # RANDEVU FORMU
    # --------------------------------------------------

    def open_appointment_form(appointment=None):
        customer_input = ft.TextField(
            label="Müşteri Adı Soyadı",
            prefix_icon=ft.Icons.PERSON,
            value=appointment["customer"] if appointment else "",
        )

        phone_input = ft.TextField(
            label="Telefon",
            prefix_icon=ft.Icons.PHONE,
            value=appointment["phone"] if appointment else "",
            keyboard_type=ft.KeyboardType.PHONE,
        )

        date_input = ft.TextField(
            label="Tarih",
            hint_text="Örnek: 10.07.2026",
            prefix_icon=ft.Icons.CALENDAR_MONTH,
            value=appointment["date"] if appointment else "",
        )

        time_input = ft.TextField(
            label="Saat",
            hint_text="Örnek: 14:30",
            prefix_icon=ft.Icons.ACCESS_TIME,
            value=appointment["time"] if appointment else "",
        )

        property_input = ft.TextField(
            label="Dükkan / Gayrimenkul",
            prefix_icon=ft.Icons.STORE,
            value=appointment["property"] if appointment else "",
        )

        note_input = ft.TextField(
            label="Randevu Notu",
            prefix_icon=ft.Icons.NOTES,
            value=appointment["note"] if appointment else "",
            multiline=True,
            min_lines=2,
            max_lines=4,
        )

        appointment_employee_options = [
            ft.DropdownOption(key="", text="Personel seçilmedi")
        ]
        for employee_item in employees:
            if employee_item["status"] == "Aktif":
                appointment_employee_options.append(
                    ft.DropdownOption(
                        key=str(employee_item["id"]),
                        text=f"{employee_item['name']} - {employee_item['position']}",
                    )
                )

        assigned_employee_input = ft.Dropdown(
            label="Atanan Personel",
            value=(
                str(appointment.get("assigned_employee_id"))
                if appointment and appointment.get("assigned_employee_id")
                else ""
            ),
            options=appointment_employee_options,
        )

        status_input = ft.Dropdown(
            label="Randevu Durumu",
            value=appointment["status"] if appointment else "Bekliyor",
            options=[
                ft.DropdownOption(
                    key="Bekliyor",
                    text="Bekliyor",
                ),
                ft.DropdownOption(
                    key="Onaylandı",
                    text="Onaylandı",
                ),
                ft.DropdownOption(
                    key="Tamamlandı",
                    text="Tamamlandı",
                ),
                ft.DropdownOption(
                    key="İptal Edildi",
                    text="İptal Edildi",
                ),
            ],
        )

        async def save_appointment(e):

            customer = (customer_input.value or "").strip()
            phone = (phone_input.value or "").strip()
            appointment_date = (date_input.value or "").strip()
            appointment_time = (time_input.value or "").strip()
            property_name = (property_input.value or "").strip()
            note = (note_input.value or "").strip()
            status = status_input.value or "Bekliyor"
            assigned_employee_id = (
                int(assigned_employee_input.value)
                if assigned_employee_input.value
                else None
            )

            if not customer:
                show_message(
                    "Müşteri adını girmelisiniz.",
                    ft.Colors.RED_700,
                )
                return

            if not appointment_date:
                show_message(
                    "Randevu tarihini girmelisiniz.",
                    ft.Colors.RED_700,
                )
                return

            if not appointment_time:
                show_message(
                    "Randevu saatini girmelisiniz.",
                    ft.Colors.RED_700,
                )
                return

            if not property_name:
                show_message(
                    "Dükkan veya gayrimenkul bilgisini girmelisiniz.",
                    ft.Colors.RED_700,
                )
                return

            # Tarih kontrolü
            try:
                datetime.strptime(
                    appointment_date,
                    "%d.%m.%Y",
                )
            except ValueError:
                show_message(
                    "Tarih 10.07.2026 şeklinde olmalıdır.",
                    ft.Colors.RED_700,
                )
                return

            # Saat kontrolü
            try:
                datetime.strptime(
                    appointment_time,
                    "%H:%M",
                )
            except ValueError:
                show_message(
                    "Saat 14:30 şeklinde olmalıdır.",
                    ft.Colors.RED_700,
                )
                return

            appointment_data = {
                "customer": customer,
                "phone": phone,
                "date": appointment_date,
                "time": appointment_time,
                "property": property_name,
                "note": note,
                "status": status,
                "assigned_employee_id": assigned_employee_id,
            }

            if appointment:
                update_appointment_db(appointment["id"], appointment_data)
                success_message = "Randevu güncellendi."
            else:
                insert_appointment_db(appointment_data)
                success_message = "Yeni randevu eklendi."

            appointments.clear()
            appointments.extend(load_appointments())

            page.pop_dialog()
            refresh_appointments_page()

            show_message(
                success_message,
                ft.Colors.GREEN_700,
            )

        async def close_form(e):
            page.pop_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(
                "Randevuyu Düzenle"
                if appointment
                else "Yeni Randevu"
            ),
            content=ft.Container(
                content=ft.Column(
                    controls=[
                        customer_input,
                        phone_input,
                        ft.Row(
                            controls=[
                                date_input,
                                time_input,
                            ],
                        ),
                        property_input,
                        assigned_employee_input,
                        note_input,
                        status_input,
                    ],
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=12,
                ),
                width=500,
                height=480,
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("İptal"),
                    on_click=close_form,
                ),
                ft.Button(
                    content=ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.SAVE,
                                color=ft.Colors.WHITE,
                            ),
                            ft.Text(
                                "Kaydet",
                                color=ft.Colors.WHITE,
                            ),
                        ],
                        tight=True,
                    ),
                    bgcolor=ft.Colors.BLUE_700,
                    on_click=save_appointment,
                ),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )

        page.show_dialog(dialog)

    # --------------------------------------------------
    # RANDEVU SİLME
    # --------------------------------------------------

    def confirm_delete_appointment(appointment):
        async def delete_appointment(e):
            delete_appointment_db(appointment["id"])
            appointments.clear()
            appointments.extend(load_appointments())

            page.pop_dialog()
            refresh_appointments_page()

            show_message(
                "Randevu silindi.",
                ft.Colors.RED_700,
            )

        async def cancel_delete(e):
            page.pop_dialog()

        delete_dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Randevuyu Sil"),
            content=ft.Text(
                f"{appointment['customer']} isimli müşterinin "
                "randevusu silinsin mi?"
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("Vazgeç"),
                    on_click=cancel_delete,
                ),
                ft.Button(
                    content=ft.Text(
                        "Sil",
                        color=ft.Colors.WHITE,
                    ),
                    bgcolor=ft.Colors.RED_700,
                    on_click=delete_appointment,
                ),
            ],
        )

        page.show_dialog(delete_dialog)

    # --------------------------------------------------
    # RANDEVU DURUM RENKLERİ
    # --------------------------------------------------

    def get_status_color(status: str):
        colors = {
            "Bekliyor": ft.Colors.ORANGE_700,
            "Onaylandı": ft.Colors.BLUE_700,
            "Tamamlandı": ft.Colors.GREEN_700,
            "İptal Edildi": ft.Colors.RED_700,
        }

        return colors.get(
            status,
            ft.Colors.GREY_700,
        )

    # --------------------------------------------------
    # RANDEVU KARTI
    # --------------------------------------------------

    def create_appointment_card(appointment):
        async def edit_click(e):
            open_appointment_form(appointment)

        async def delete_click(e):
            confirm_delete_appointment(appointment)

        phone_text = appointment["phone"]

        if not phone_text:
            phone_text = "Telefon belirtilmedi"

        note_text = appointment["note"]

        if not note_text:
            note_text = "Not eklenmedi"

        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.CircleAvatar(
                                content=ft.Icon(
                                    ft.Icons.PERSON,
                                    color=ft.Colors.WHITE,
                                ),
                                bgcolor=ft.Colors.BLUE_700,
                            ),
                            ft.Column(
                                controls=[
                                    ft.Text(
                                        appointment["customer"],
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        phone_text,
                                        size=12,
                                        color=ft.Colors.GREY_600,
                                    ),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            ft.Container(
                                content=ft.Text(
                                    appointment["status"],
                                    size=11,
                                    color=ft.Colors.WHITE,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                bgcolor=get_status_color(
                                    appointment["status"]
                                ),
                                border_radius=20,
                                padding=ft.Padding.symmetric(
                                    horizontal=10,
                                    vertical=5,
                                ),
                            ),
                        ],
                    ),
                    ft.Divider(),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.CALENDAR_MONTH,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                appointment["date"],
                                size=13,
                            ),
                            ft.Icon(
                                ft.Icons.ACCESS_TIME,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                appointment["time"],
                                size=13,
                                weight=ft.FontWeight.BOLD,
                            ),
                        ],
                        spacing=7,
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.STORE,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                appointment["property"],
                                size=13,
                                expand=True,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.BADGE,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                (
                                    customer.get("interested_employee_name")
                                    or "İlgilenen personel seçilmedi"
                                ),
                                size=13,
                                expand=True,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.BADGE,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                (
                                    property_item.get("assigned_employee_name")
                                    or "İlgilenen personel seçilmedi"
                                ),
                                size=13,
                                expand=True,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.NOTES,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                note_text,
                                size=12,
                                color=ft.Colors.GREY_600,
                                expand=True,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.TextButton(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(ft.Icons.EDIT, size=18),
                                        ft.Text("Düzenle"),
                                    ],
                                    tight=True,
                                ),
                                on_click=edit_click,
                            ),
                            ft.TextButton(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(ft.Icons.DELETE, size=18),
                                        ft.Text("Sil"),
                                    ],
                                    tight=True,
                                ),
                                on_click=delete_click,
                                style=ft.ButtonStyle(
                                    color=ft.Colors.RED_700,
                                ),
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.END,
                    ),
                ],
                spacing=8,
            ),
            bgcolor=ft.Colors.WHITE,
            padding=15,
            border_radius=12,
            shadow=ft.BoxShadow(
                blur_radius=8,
                color=ft.Colors.with_opacity(
                    0.08,
                    ft.Colors.BLACK,
                ),
                offset=ft.Offset(0, 3),
            ),
        )

    # --------------------------------------------------
    # RANDEVULAR SAYFASI
    # --------------------------------------------------

    def build_appointments_page():
        async def add_appointment_click(e):
            open_appointment_form()

        waiting_count = sum(
            1
            for appointment in appointments
            if appointment["status"] == "Bekliyor"
        )

        approved_count = sum(
            1
            for appointment in appointments
            if appointment["status"] == "Onaylandı"
        )

        completed_count = sum(
            1
            for appointment in appointments
            if appointment["status"] == "Tamamlandı"
        )

        appointment_controls = [
            ft.Row(
                controls=[
                    ft.Column(
                        controls=[
                            ft.Text(
                                "Randevu Yönetimi",
                                size=20,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                f"Toplam {len(appointments)} randevu",
                                size=13,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        spacing=2,
                    ),
                    ft.Button(
                        content=ft.Row(
                            controls=[
                                ft.Icon(
                                    ft.Icons.ADD,
                                    color=ft.Colors.WHITE,
                                ),
                                ft.Text(
                                    "Yeni Randevu",
                                    color=ft.Colors.WHITE,
                                    weight=ft.FontWeight.BOLD,
                                ),
                            ],
                            tight=True,
                        ),
                        bgcolor=ft.Colors.BLUE_700,
                        on_click=add_appointment_click,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            ft.ResponsiveRow(
                controls=[
                    create_stat_card(
                        "Bekliyor",
                        str(waiting_count),
                        ft.Icons.SCHEDULE,
                        ft.Colors.ORANGE_700,
                    ),
                    create_stat_card(
                        "Onaylandı",
                        str(approved_count),
                        ft.Icons.CHECK_CIRCLE,
                        ft.Colors.BLUE_700,
                    ),
                    create_stat_card(
                        "Tamamlandı",
                        str(completed_count),
                        ft.Icons.TASK_ALT,
                        ft.Colors.GREEN_700,
                    ),
                ],
                spacing=10,
                run_spacing=10,
            ),
        ]

        if appointments:
            sorted_appointments = sorted(
                appointments,
                key=lambda item: (
                    datetime.strptime(
                        item["date"],
                        "%d.%m.%Y",
                    ),
                    item["time"],
                ),
            )

            for appointment in sorted_appointments:
                appointment_controls.append(
                    create_appointment_card(appointment)
                )

        else:
            appointment_controls.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Icon(
                                ft.Icons.EVENT_BUSY,
                                size=70,
                                color=ft.Colors.GREY_400,
                            ),
                            ft.Text(
                                "Henüz randevu bulunmuyor.",
                                size=18,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                "Yeni Randevu butonunu kullanarak "
                                "ilk randevuyu oluşturabilirsiniz.",
                                text_align=ft.TextAlign.CENTER,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=40,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            )

        return appointment_controls

    def refresh_appointments_page():
        if selected_page != "Randevular":
            return

        content_area.controls.clear()
        content_area.controls.extend(
            build_appointments_page()
        )

        page.update()

    # --------------------------------------------------
    # İSTATİSTİK KARTI
    # --------------------------------------------------

    def create_stat_card(
        title: str,
        value: str,
        icon,
        color,
    ):
        return ft.Container(
            content=ft.Row(
                controls=[
                    ft.Container(
                        content=ft.Icon(
                            icon,
                            color=ft.Colors.WHITE,
                        ),
                        bgcolor=color,
                        width=45,
                        height=45,
                        border_radius=10,
                        alignment=ft.Alignment.CENTER,
                    ),
                    ft.Column(
                        controls=[
                            ft.Text(
                                title,
                                size=12,
                                color=ft.Colors.GREY_600,
                            ),
                            ft.Text(
                                value,
                                size=22,
                                weight=ft.FontWeight.BOLD,
                            ),
                        ],
                        spacing=1,
                    ),
                ],
            ),
            bgcolor=ft.Colors.WHITE,
            padding=12,
            border_radius=12,
            col={
                "xs": 12,
                "sm": 4,
            },
        )

    # --------------------------------------------------
    # BOŞ SAYFA
    # --------------------------------------------------

    def create_empty_page(
        title: str,
        description: str,
        icon,
    ):
        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Icon(
                        icon,
                        size=70,
                        color=ft.Colors.BLUE_GREY_300,
                    ),
                    ft.Text(
                        title,
                        size=22,
                        weight=ft.FontWeight.BOLD,
                    ),
                    ft.Text(
                        description,
                        size=14,
                        color=ft.Colors.GREY_600,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
            ),
            bgcolor=ft.Colors.WHITE,
            border_radius=15,
            padding=30,
            expand=True,
            alignment=ft.Alignment.CENTER,
        )

    # --------------------------------------------------
    # ÇALIŞANLAR
    # --------------------------------------------------

    def employee_status_color(status: str):
        if status == "Aktif":
            return ft.Colors.GREEN_700
        return ft.Colors.GREY_600

    def refresh_employees_page():
        if selected_page != "Çalışanlar":
            return

        content_area.controls.clear()
        content_area.controls.extend(build_employees_page())
        page.update()

    def open_employee_form(employee=None):
        name_input = ft.TextField(
            label="Ad Soyad",
            prefix_icon=ft.Icons.PERSON,
            value=employee["name"] if employee else "",
        )

        phone_input = ft.TextField(
            label="Telefon",
            prefix_icon=ft.Icons.PHONE,
            value=employee["phone"] if employee else "",
            keyboard_type=ft.KeyboardType.PHONE,
        )

        email_input = ft.TextField(
            label="E-posta",
            prefix_icon=ft.Icons.EMAIL,
            value=employee["email"] if employee else "",
            keyboard_type=ft.KeyboardType.EMAIL,
        )

        position_input = ft.Dropdown(
            label="Görev",
            value=employee["position"] if employee else "Kiralık Danışmanı",
            options=[
                ft.DropdownOption(
                    key="Kiralık Danışmanı",
                    text="Kiralık Danışmanı",
                ),
                ft.DropdownOption(
                    key="Satılık Danışmanı",
                    text="Satılık Danışmanı",
                ),
                ft.DropdownOption(
                    key="Müdür",
                    text="Müdür",
                ),
                ft.DropdownOption(
                    key="Sekreter",
                    text="Sekreter",
                ),
                ft.DropdownOption(
                    key="Brandacı",
                    text="Brandacı",
                ),
            ],
        )

        username_input = ft.TextField(
            label="Kullanıcı Adı",
            prefix_icon=ft.Icons.ACCOUNT_CIRCLE,
            value=employee["username"] if employee else "",
        )

        password_input = ft.TextField(
            label="Şifre",
            prefix_icon=ft.Icons.LOCK,
            password=True,
            can_reveal_password=True,
            hint_text=(
                "Değiştirmek istemiyorsanız boş bırakın"
                if employee
                else "Çalışanın giriş şifresi"
            ),
        )

        status_input = ft.Dropdown(
            label="Durum",
            value=employee["status"] if employee else "Aktif",
            options=[
                ft.DropdownOption(key="Aktif", text="Aktif"),
                ft.DropdownOption(key="Pasif", text="Pasif"),
            ],
        )

        async def close_form(e):
            page.pop_dialog()

        async def save_employee(e):
            nonlocal employees

            name = (name_input.value or "").strip()
            phone = (phone_input.value or "").strip()
            email = (email_input.value or "").strip()
            position = position_input.value or "Kiralık Danışmanı"
            username = (username_input.value or "").strip()
            password = (password_input.value or "").strip()
            status = status_input.value or "Aktif"

            if not name:
                show_message(
                    "Ad soyad alanı zorunludur.",
                    ft.Colors.RED_700,
                )
                return

            if not phone:
                show_message(
                    "Telefon alanı zorunludur.",
                    ft.Colors.RED_700,
                )
                return

            if len(username) < 3:
                show_message(
                    "Kullanıcı adı en az 3 karakter olmalıdır.",
                    ft.Colors.RED_700,
                )
                return

            if employee is None and len(password) < 6:
                show_message(
                    "Yeni çalışan şifresi en az 6 karakter olmalıdır.",
                    ft.Colors.RED_700,
                )
                return

            if employee is not None and password and len(password) < 6:
                show_message(
                    "Yeni şifre en az 6 karakter olmalıdır.",
                    ft.Colors.RED_700,
                )
                return

            data = {
                "name": name,
                "phone": phone,
                "email": email,
                "position": position,
                "username": username,
                "password": password,
                "status": status,
            }

            try:
                if employee:
                    update_employee_account(employee["id"], data)
                    message = "Çalışan bilgileri güncellendi."
                else:
                    insert_employee_account(data)
                    message = "Yeni çalışan oluşturuldu."

                employees = load_employee_accounts()

            except sqlite3.IntegrityError:
                show_message(
                    "Bu kullanıcı adı başka bir hesapta kullanılıyor.",
                    ft.Colors.RED_700,
                )
                return
            except sqlite3.Error as error:
                show_message(
                    f"Veritabanı hatası: {error}",
                    ft.Colors.RED_700,
                )
                return

            page.pop_dialog()
            refresh_employees_page()
            show_message(message, ft.Colors.GREEN_700)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(
                "Çalışanı Düzenle" if employee else "Yeni Çalışan"
            ),
            content=ft.Container(
                content=ft.Column(
                    controls=[
                        name_input,
                        phone_input,
                        email_input,
                        position_input,
                        username_input,
                        password_input,
                        status_input,
                    ],
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=12,
                ),
                width=500,
                height=520,
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("İptal"),
                    on_click=close_form,
                ),
                ft.Button(
                    content=ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.SAVE,
                                color=ft.Colors.WHITE,
                            ),
                            ft.Text(
                                "Kaydet",
                                color=ft.Colors.WHITE,
                            ),
                        ],
                        tight=True,
                    ),
                    bgcolor=ft.Colors.BLUE_700,
                    on_click=save_employee,
                ),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )

        page.show_dialog(dialog)

    def confirm_delete_employee(employee):
        async def cancel_delete(e):
            page.pop_dialog()

        async def delete_employee(e):
            nonlocal employees

            try:
                delete_employee_account(employee["id"])
                employees = load_employee_accounts()
            except sqlite3.Error as error:
                page.pop_dialog()
                show_message(
                    f"Veritabanı hatası: {error}",
                    ft.Colors.RED_700,
                )
                return

            page.pop_dialog()
            refresh_employees_page()
            show_message("Çalışan silindi.", ft.Colors.RED_700)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Çalışanı Sil"),
            content=ft.Text(
                f"{employee['name']} isimli çalışan silinsin mi?"
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("Vazgeç"),
                    on_click=cancel_delete,
                ),
                ft.Button(
                    content=ft.Text(
                        "Sil",
                        color=ft.Colors.WHITE,
                    ),
                    bgcolor=ft.Colors.RED_700,
                    on_click=delete_employee,
                ),
            ],
        )

        page.show_dialog(dialog)

    def create_employee_card(employee):
        async def edit_click(e):
            open_employee_form(employee)

        async def delete_click(e):
            confirm_delete_employee(employee)

        email_text = employee["email"] or "E-posta belirtilmedi"

        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.CircleAvatar(
                                content=ft.Text(
                                    employee["name"][:1].upper(),
                                    color=ft.Colors.WHITE,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                bgcolor=ft.Colors.BLUE_700,
                            ),
                            ft.Column(
                                controls=[
                                    ft.Text(
                                        employee["name"],
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        employee["position"],
                                        size=12,
                                        color=ft.Colors.GREY_600,
                                    ),
                                ],
                                expand=True,
                                spacing=2,
                            ),
                            ft.Container(
                                content=ft.Text(
                                    employee["status"],
                                    size=11,
                                    color=ft.Colors.WHITE,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                bgcolor=employee_status_color(
                                    employee["status"]
                                ),
                                border_radius=20,
                                padding=ft.Padding.symmetric(
                                    horizontal=10,
                                    vertical=5,
                                ),
                            ),
                        ],
                    ),
                    ft.Divider(),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.PHONE,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(employee["phone"], size=13),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.EMAIL,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                email_text,
                                size=13,
                                expand=True,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.ACCOUNT_CIRCLE,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                f"Kullanıcı adı: {employee['username']}",
                                size=13,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.TextButton(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(ft.Icons.EDIT, size=18),
                                        ft.Text("Düzenle"),
                                    ],
                                    tight=True,
                                ),
                                on_click=edit_click,
                            ),
                            ft.TextButton(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(ft.Icons.DELETE, size=18),
                                        ft.Text("Sil"),
                                    ],
                                    tight=True,
                                ),
                                on_click=delete_click,
                                style=ft.ButtonStyle(
                                    color=ft.Colors.RED_700,
                                ),
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.END,
                    ),
                ],
                spacing=8,
            ),
            bgcolor=ft.Colors.WHITE,
            padding=15,
            border_radius=12,
            shadow=ft.BoxShadow(
                blur_radius=8,
                color=ft.Colors.with_opacity(
                    0.08,
                    ft.Colors.BLACK,
                ),
                offset=ft.Offset(0, 3),
            ),
        )

    def build_employees_page():
        async def add_employee_click(e):
            open_employee_form()

        active_count = sum(
            1 for employee in employees
            if employee["status"] == "Aktif"
        )
        passive_count = len(employees) - active_count

        controls = [
            ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Image(
                            src="kalem_logo_v2.png",
                            width=105,
                            height=65,
                            fit="contain",
                        ),
                        ft.Column(
                            controls=[
                                ft.Text(
                                    "Kalem Emlak",
                                    size=20,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                ft.Text(
                                    "Aylık Faaliyet Raporu",
                                    size=13,
                                    color=ft.Colors.GREY_600,
                                ),
                            ],
                            spacing=2,
                        ),
                    ],
                ),
                bgcolor=ft.Colors.WHITE,
                padding=14,
                border_radius=12,
            ),
            ft.Row(
                controls=[
                    ft.Column(
                        controls=[
                            ft.Text(
                                "Çalışan Yönetimi",
                                size=20,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                f"Toplam {len(employees)} çalışan",
                                size=13,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        spacing=2,
                    ),
                    ft.Button(
                        content=ft.Row(
                            controls=[
                                ft.Icon(
                                    ft.Icons.PERSON_ADD,
                                    color=ft.Colors.WHITE,
                                ),
                                ft.Text(
                                    "Yeni Çalışan",
                                    color=ft.Colors.WHITE,
                                    weight=ft.FontWeight.BOLD,
                                ),
                            ],
                            tight=True,
                        ),
                        bgcolor=ft.Colors.BLUE_700,
                        on_click=add_employee_click,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            ft.ResponsiveRow(
                controls=[
                    create_stat_card(
                        "Toplam",
                        str(len(employees)),
                        ft.Icons.GROUP,
                        ft.Colors.BLUE_700,
                    ),
                    create_stat_card(
                        "Aktif",
                        str(active_count),
                        ft.Icons.CHECK_CIRCLE,
                        ft.Colors.GREEN_700,
                    ),
                    create_stat_card(
                        "Pasif",
                        str(passive_count),
                        ft.Icons.PERSON_OFF,
                        ft.Colors.GREY_600,
                    ),
                ],
                spacing=10,
                run_spacing=10,
            ),
        ]

        if employees:
            for employee in sorted(
                employees,
                key=lambda item: item["name"].lower(),
            ):
                controls.append(create_employee_card(employee))
        else:
            controls.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Icon(
                                ft.Icons.GROUP_OFF,
                                size=70,
                                color=ft.Colors.GREY_400,
                            ),
                            ft.Text(
                                "Henüz çalışan bulunmuyor.",
                                size=18,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                "Yeni Çalışan butonuna basarak "
                                "ilk çalışanı ekleyebilirsiniz.",
                                text_align=ft.TextAlign.CENTER,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=40,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            )

        return controls

    # --------------------------------------------------
    # MÜŞTERİLER
    # --------------------------------------------------

    def customer_status_color(status: str):
        colors = {
            "Aktif": ft.Colors.GREEN_700,
            "Potansiyel": ft.Colors.ORANGE_700,
            "Pasif": ft.Colors.GREY_600,
        }
        return colors.get(status, ft.Colors.BLUE_GREY_600)

    def customer_category_color(category: str):
        colors = {
            "VIP": ft.Colors.PURPLE_700,
            "Potansiyelli": ft.Colors.ORANGE_700,
            "Yeni": ft.Colors.BLUE_700,
        }
        return colors.get(category, ft.Colors.BLUE_GREY_600)

    def refresh_customers_page():
        if selected_page != "Müşteriler":
            return

        content_area.controls.clear()
        content_area.controls.extend(build_customers_page())
        page.update()

    def refresh_nearby_customers_page():
        if selected_page != "Yakın Müşteriler":
            return

        content_area.controls.clear()
        content_area.controls.extend(build_nearby_customers_page())
        page.update()

    def open_customer_form(customer=None):
        name_input = ft.TextField(
            label="Ad Soyad",
            prefix_icon=ft.Icons.PERSON,
            value=customer["name"] if customer else "",
        )

        phone_input = ft.TextField(
            label="Telefon",
            prefix_icon=ft.Icons.PHONE,
            value=customer["phone"] if customer else "",
            keyboard_type=ft.KeyboardType.PHONE,
        )

        email_input = ft.TextField(
            label="E-posta",
            prefix_icon=ft.Icons.EMAIL,
            value=customer["email"] if customer else "",
            keyboard_type=ft.KeyboardType.EMAIL,
        )

        property_type_input = ft.Dropdown(
            label="İlgilendiği Gayrimenkul",
            value=customer["property_type"] if customer else "Satılık Dükkan",
            options=[
                ft.DropdownOption(
                    key="Satılık Dükkan",
                    text="Satılık Dükkan",
                ),
                ft.DropdownOption(
                    key="Kiralık Dükkan",
                    text="Kiralık Dükkan",
                ),
                ft.DropdownOption(
                    key="Satılık Ofis",
                    text="Satılık Ofis",
                ),
                ft.DropdownOption(
                    key="Kiralık Ofis",
                    text="Kiralık Ofis",
                ),
                ft.DropdownOption(
                    key="Satılık Arsa",
                    text="Satılık Arsa",
                ),
                ft.DropdownOption(
                    key="Diğer",
                    text="Diğer",
                ),
            ],
        )

        budget_input = ft.TextField(
            label="Bütçe",
            hint_text="Örnek: 4.500.000 TL",
            prefix_icon=ft.Icons.ATTACH_MONEY,
            value=customer["budget"] if customer else "",
        )

        district_input = ft.TextField(
            label="İlçe / Bölge",
            prefix_icon=ft.Icons.LOCATION_ON,
            value=customer["district"] if customer else "",
        )

        employee_options = [
            ft.DropdownOption(
                key="",
                text="Personel seçilmedi",
            )
        ]

        for employee_item in employees:
            if employee_item["status"] == "Aktif":
                employee_options.append(
                    ft.DropdownOption(
                        key=str(employee_item["id"]),
                        text=(
                            f"{employee_item['name']} - "
                            f"{employee_item['position']}"
                        ),
                    )
                )

        interested_employee_input = ft.Dropdown(
            label="İlgilenen Personel",
            value=(
                str(customer["interested_employee_id"])
                if customer
                and customer.get("interested_employee_id") is not None
                else ""
            ),
            options=employee_options,
        )

        customer_category_input = ft.Dropdown(
            label="Müşteri Niteliği",
            value=(
                customer.get("customer_category", "Yeni")
                if customer
                else "Yeni"
            ),
            options=[
                ft.DropdownOption(key="VIP", text="VIP"),
                ft.DropdownOption(
                    key="Potansiyelli",
                    text="Potansiyelli",
                ),
                ft.DropdownOption(key="Yeni", text="Yeni"),
            ],
        )

        status_input = ft.Dropdown(
            label="Müşteri Durumu",
            value=customer["status"] if customer else "Aktif",
            options=[
                ft.DropdownOption(key="Aktif", text="Aktif"),
                ft.DropdownOption(key="Potansiyel", text="Potansiyel"),
                ft.DropdownOption(key="Pasif", text="Pasif"),
            ],
        )

        note_input = ft.TextField(
            label="Müşteri Notu",
            prefix_icon=ft.Icons.NOTES,
            value=customer["note"] if customer else "",
            multiline=True,
            min_lines=2,
            max_lines=4,
        )

        async def close_form(e):
            page.pop_dialog()

        async def save_customer(e):
            nonlocal customers

            name = (name_input.value or "").strip()
            phone = (phone_input.value or "").strip()
            email = (email_input.value or "").strip()
            property_type = (
                property_type_input.value or "Satılık Dükkan"
            )
            budget = (budget_input.value or "").strip()
            district = (district_input.value or "").strip()
            status = status_input.value or "Aktif"
            customer_category = (
                customer_category_input.value or "Yeni"
            )
            note = (note_input.value or "").strip()

            interested_employee_id = None

            if interested_employee_input.value:
                try:
                    interested_employee_id = int(
                        interested_employee_input.value
                    )
                except ValueError:
                    show_message(
                        "İlgilenen personel seçimi geçersiz.",
                        ft.Colors.RED_700,
                    )
                    return

            if not name:
                show_message(
                    "Ad soyad alanı zorunludur.",
                    ft.Colors.RED_700,
                )
                return

            if not phone:
                show_message(
                    "Telefon alanı zorunludur.",
                    ft.Colors.RED_700,
                )
                return

            duplicate_phone = any(
                item["phone"] == phone
                and (customer is None or item["id"] != customer["id"])
                for item in customers
            )

            if duplicate_phone:
                show_message(
                    "Bu telefon numarası başka bir müşteride kayıtlı.",
                    ft.Colors.RED_700,
                )
                return

            customer_data = {
                "name": name,
                "phone": phone,
                "email": email,
                "property_type": property_type,
                "budget": budget,
                "district": district,
                "status": status,
                "note": note,
                "interested_employee_id": interested_employee_id,
                "customer_category": customer_category,
            }

            try:
                if customer:
                    update_customer(
                        customer["id"],
                        customer_data,
                    )
                    log_event(
                        current_user_id,
                        current_user_name,
                        current_user_role,
                        "Müşteri güncellendi",
                        "Müşteri",
                        customer["id"],
                        customer_data["name"],
                    )
                    message = "Müşteri bilgileri güncellendi."
                else:
                    new_customer_id = insert_customer(customer_data)
                    log_event(
                        current_user_id,
                        current_user_name,
                        current_user_role,
                        "Müşteri oluşturuldu",
                        "Müşteri",
                        new_customer_id,
                        customer_data["name"],
                    )
                    message = "Yeni müşteri eklendi."
            except sqlite3.IntegrityError:
                show_message(
                    "Bu telefon numarası başka bir müşteride kayıtlı.",
                    ft.Colors.RED_700,
                )
                return
            except sqlite3.Error as error:
                show_message(
                    f"Veritabanı hatası: {error}",
                    ft.Colors.RED_700,
                )
                return

            customers = load_customers()

            page.pop_dialog()
            refresh_customers_page()
            show_message(message, ft.Colors.GREEN_700)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(
                "Müşteriyi Düzenle" if customer else "Yeni Müşteri"
            ),
            content=ft.Container(
                content=ft.Column(
                    controls=[
                        name_input,
                        phone_input,
                        email_input,
                        property_type_input,
                        budget_input,
                        district_input,
                        interested_employee_input,
                        customer_category_input,
                        status_input,
                        note_input,
                    ],
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=12,
                ),
                width=500,
                height=560,
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("İptal"),
                    on_click=close_form,
                ),
                ft.Button(
                    content=ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.SAVE,
                                color=ft.Colors.WHITE,
                            ),
                            ft.Text(
                                "Kaydet",
                                color=ft.Colors.WHITE,
                            ),
                        ],
                        tight=True,
                    ),
                    bgcolor=ft.Colors.BLUE_700,
                    on_click=save_customer,
                ),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )

        page.show_dialog(dialog)

    def confirm_delete_customer(customer):
        async def cancel_delete(e):
            page.pop_dialog()

        async def delete_customer(e):
            nonlocal customers

            try:
                delete_customer_from_database(customer["id"])
                log_event(
                    current_user_id,
                    current_user_name,
                    current_user_role,
                    "Müşteri silindi",
                    "Müşteri",
                    customer["id"],
                    customer.get("name", ""),
                )
                customers = load_customers()
            except sqlite3.Error as error:
                page.pop_dialog()
                show_message(
                    f"Veritabanı hatası: {error}",
                    ft.Colors.RED_700,
                )
                return

            page.pop_dialog()
            refresh_customers_page()
            show_message("Müşteri silindi.", ft.Colors.RED_700)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Müşteriyi Sil"),
            content=ft.Text(
                f"{customer['name']} isimli müşteri silinsin mi?"
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("Vazgeç"),
                    on_click=cancel_delete,
                ),
                ft.Button(
                    content=ft.Text(
                        "Sil",
                        color=ft.Colors.WHITE,
                    ),
                    bgcolor=ft.Colors.RED_700,
                    on_click=delete_customer,
                ),
            ],
        )

        page.show_dialog(dialog)

    def create_customer_card(customer):
        async def edit_click(e):
            open_customer_form(customer)

        async def delete_click(e):
            confirm_delete_customer(customer)

        async def favorite_click(e):
            nonlocal customers

            new_favorite_value = not bool(customer.get("favorite", 0))

            try:
                set_customer_favorite(
                    customer["id"],
                    new_favorite_value,
                )
                customers = load_customers()
            except sqlite3.Error as error:
                show_message(
                    f"Veritabanı hatası: {error}",
                    ft.Colors.RED_700,
                )
                return

            if selected_page == "Müşteriler":
                refresh_customers_page()
            elif selected_page == "Yakın Müşteriler":
                refresh_nearby_customers_page()

            show_message(
                (
                    "Müşteri Yakın Müşteriler'e eklendi."
                    if new_favorite_value
                    else "Müşteri Yakın Müşteriler'den çıkarıldı."
                ),
                (
                    ft.Colors.ORANGE_700
                    if new_favorite_value
                    else ft.Colors.GREY_700
                ),
            )

        email_text = customer["email"] or "E-posta belirtilmedi"
        budget_text = customer["budget"] or "Bütçe belirtilmedi"
        district_text = customer["district"] or "Bölge belirtilmedi"
        note_text = customer["note"] or "Not eklenmedi"

        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.CircleAvatar(
                                content=ft.Text(
                                    customer["name"][:1].upper(),
                                    color=ft.Colors.WHITE,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                bgcolor=ft.Colors.BLUE_700,
                            ),
                            ft.Column(
                                controls=[
                                    ft.Text(
                                        customer["name"],
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        customer["property_type"],
                                        size=12,
                                        color=ft.Colors.GREY_600,
                                    ),
                                ],
                                expand=True,
                                spacing=2,
                            ),
                            ft.Column(
                                controls=[
                                    ft.Container(
                                        content=ft.Text(
                                            customer.get(
                                                "customer_category",
                                                "Yeni",
                                            ),
                                            size=11,
                                            color=ft.Colors.WHITE,
                                            weight=ft.FontWeight.BOLD,
                                        ),
                                        bgcolor=customer_category_color(
                                            customer.get(
                                                "customer_category",
                                                "Yeni",
                                            )
                                        ),
                                        border_radius=20,
                                        padding=ft.Padding.symmetric(
                                            horizontal=10,
                                            vertical=5,
                                        ),
                                    ),
                                    ft.Container(
                                        content=ft.Text(
                                            customer["status"],
                                            size=10,
                                            color=ft.Colors.WHITE,
                                            weight=ft.FontWeight.BOLD,
                                        ),
                                        bgcolor=customer_status_color(
                                            customer["status"]
                                        ),
                                        border_radius=20,
                                        padding=ft.Padding.symmetric(
                                            horizontal=8,
                                            vertical=4,
                                        ),
                                    ),
                                ],
                                spacing=5,
                                horizontal_alignment=ft.CrossAxisAlignment.END,
                            ),
                        ],
                    ),
                    ft.Divider(),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.PHONE,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(customer["phone"], size=13),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.EMAIL,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                email_text,
                                size=13,
                                expand=True,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.LOCATION_ON,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(district_text, size=13),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.ATTACH_MONEY,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                f"Bütçe: {budget_text}",
                                size=13,
                                weight=ft.FontWeight.BOLD,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.NOTES,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                note_text,
                                size=12,
                                color=ft.Colors.GREY_600,
                                expand=True,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.TextButton(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(
                                            (
                                                ft.Icons.FAVORITE
                                                if bool(
                                                    customer.get(
                                                        "favorite",
                                                        0,
                                                    )
                                                )
                                                else ft.Icons.FAVORITE_BORDER
                                            ),
                                            size=18,
                                            color=(
                                                ft.Colors.RED_600
                                                if bool(
                                                    customer.get(
                                                        "favorite",
                                                        0,
                                                    )
                                                )
                                                else ft.Colors.GREY_700
                                            ),
                                        ),
                                        ft.Text(
                                            (
                                                "Favoriden Çıkar"
                                                if bool(
                                                    customer.get(
                                                        "favorite",
                                                        0,
                                                    )
                                                )
                                                else "Favori"
                                            )
                                        ),
                                    ],
                                    tight=True,
                                ),
                                on_click=favorite_click,
                            ),
                            ft.TextButton(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(ft.Icons.EDIT, size=18),
                                        ft.Text("Düzenle"),
                                    ],
                                    tight=True,
                                ),
                                on_click=edit_click,
                            ),
                            ft.TextButton(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(ft.Icons.DELETE, size=18),
                                        ft.Text("Sil"),
                                    ],
                                    tight=True,
                                ),
                                on_click=delete_click,
                                style=ft.ButtonStyle(
                                    color=ft.Colors.RED_700,
                                ),
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.END,
                        wrap=True,
                    ),
                ],
                spacing=8,
            ),
            bgcolor=ft.Colors.WHITE,
            padding=15,
            border_radius=12,
            shadow=ft.BoxShadow(
                blur_radius=8,
                color=ft.Colors.with_opacity(
                    0.08,
                    ft.Colors.BLACK,
                ),
                offset=ft.Offset(0, 3),
            ),
        )

    def build_customers_page():
        async def add_customer_click(e):
            open_customer_form()

        async def search_changed(e):
            nonlocal customer_search_query
            customer_search_query = (
                e.control.value or ""
            ).strip().lower()
            refresh_customers_page()

        async def category_changed(e):
            nonlocal customer_category_filter
            customer_category_filter = e.control.data
            refresh_customers_page()

        vip_count = sum(
            1 for customer in customers
            if customer.get("customer_category", "Yeni") == "VIP"
        )
        potential_count = sum(
            1 for customer in customers
            if customer.get("customer_category", "Yeni") == "Potansiyelli"
        )
        new_count = sum(
            1 for customer in customers
            if customer.get("customer_category", "Yeni") == "Yeni"
        )

        filtered_customers = customers

        if customer_category_filter != "Tümü":
            filtered_customers = [
                customer
                for customer in filtered_customers
                if customer.get("customer_category", "Yeni")
                == customer_category_filter
            ]

        if customer_search_query:
            filtered_customers = [
                customer
                for customer in filtered_customers
                if customer_search_query in customer["name"].lower()
                or customer_search_query in customer["phone"].lower()
                or customer_search_query in customer["district"].lower()
                or customer_search_query
                in customer["property_type"].lower()
                or customer_search_query
                in (
                    customer.get("interested_employee_name")
                    or ""
                ).lower()
                or customer_search_query
                in customer.get("customer_category", "Yeni").lower()
            ]

        search_input = ft.TextField(
            label="Müşteri ara",
            hint_text="Ad, telefon, bölge veya gayrimenkul türü",
            prefix_icon=ft.Icons.SEARCH,
            value=customer_search_query,
            on_change=search_changed,
        )

        controls = [
            ft.Row(
                controls=[
                    ft.Column(
                        controls=[
                            ft.Text(
                                "Müşteri Yönetimi",
                                size=20,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                f"Toplam {len(customers)} müşteri",
                                size=13,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        spacing=2,
                    ),
                    ft.Button(
                        content=ft.Row(
                            controls=[
                                ft.Icon(
                                    ft.Icons.PERSON_ADD,
                                    color=ft.Colors.WHITE,
                                ),
                                ft.Text(
                                    "Yeni Müşteri",
                                    color=ft.Colors.WHITE,
                                    weight=ft.FontWeight.BOLD,
                                ),
                            ],
                            tight=True,
                        ),
                        bgcolor=ft.Colors.BLUE_700,
                        on_click=add_customer_click,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            ft.ResponsiveRow(
                controls=[
                    create_stat_card(
                        "Toplam",
                        str(len(customers)),
                        ft.Icons.GROUP,
                        ft.Colors.BLUE_GREY_700,
                    ),
                    create_stat_card(
                        "VIP",
                        str(vip_count),
                        ft.Icons.STAR,
                        ft.Colors.PURPLE_700,
                    ),
                    create_stat_card(
                        "Potansiyelli",
                        str(potential_count),
                        ft.Icons.LOCAL_FIRE_DEPARTMENT,
                        ft.Colors.ORANGE_700,
                    ),
                    create_stat_card(
                        "Yeni",
                        str(new_count),
                        ft.Icons.PERSON_ADD,
                        ft.Colors.BLUE_700,
                    ),
                ],
                spacing=10,
                run_spacing=10,
            ),
            ft.Row(
                controls=[
                    ft.Button(
                        content=ft.Text("Tüm Müşteriler"),
                        data="Tümü",
                        bgcolor=(
                            ft.Colors.BLUE_GREY_700
                            if customer_category_filter == "Tümü"
                            else ft.Colors.WHITE
                        ),
                        color=(
                            ft.Colors.WHITE
                            if customer_category_filter == "Tümü"
                            else ft.Colors.BLUE_GREY_800
                        ),
                        on_click=category_changed,
                    ),
                    ft.Button(
                        content=ft.Text("⭐ VIP"),
                        data="VIP",
                        bgcolor=(
                            ft.Colors.PURPLE_700
                            if customer_category_filter == "VIP"
                            else ft.Colors.WHITE
                        ),
                        color=(
                            ft.Colors.WHITE
                            if customer_category_filter == "VIP"
                            else ft.Colors.PURPLE_700
                        ),
                        on_click=category_changed,
                    ),
                    ft.Button(
                        content=ft.Text("🔥 Potansiyelli"),
                        data="Potansiyelli",
                        bgcolor=(
                            ft.Colors.ORANGE_700
                            if customer_category_filter == "Potansiyelli"
                            else ft.Colors.WHITE
                        ),
                        color=(
                            ft.Colors.WHITE
                            if customer_category_filter == "Potansiyelli"
                            else ft.Colors.ORANGE_700
                        ),
                        on_click=category_changed,
                    ),
                    ft.Button(
                        content=ft.Text("🆕 Yeni"),
                        data="Yeni",
                        bgcolor=(
                            ft.Colors.BLUE_700
                            if customer_category_filter == "Yeni"
                            else ft.Colors.WHITE
                        ),
                        color=(
                            ft.Colors.WHITE
                            if customer_category_filter == "Yeni"
                            else ft.Colors.BLUE_700
                        ),
                        on_click=category_changed,
                    ),
                ],
                wrap=True,
                spacing=8,
            ),
            search_input,
        ]

        if filtered_customers:
            for customer in sorted(
                filtered_customers,
                key=lambda item: item["name"].lower(),
            ):
                controls.append(create_customer_card(customer))
        else:
            controls.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Icon(
                                ft.Icons.PERSON_SEARCH,
                                size=70,
                                color=ft.Colors.GREY_400,
                            ),
                            ft.Text(
                                "Müşteri bulunamadı.",
                                size=18,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                "Arama kelimesini değiştirin veya "
                                "yeni müşteri ekleyin.",
                                text_align=ft.TextAlign.CENTER,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=40,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            )

        return controls

    def build_nearby_customers_page():
        favorite_customers = [
            customer
            for customer in customers
            if bool(customer.get("favorite", 0))
        ]

        controls = [
            ft.Column(
                controls=[
                    ft.Text(
                        "Yakın Müşteriler",
                        size=20,
                        weight=ft.FontWeight.BOLD,
                    ),
                    ft.Text(
                        (
                            f"Favoriye eklenmiş "
                            f"{len(favorite_customers)} müşteri"
                        ),
                        size=13,
                        color=ft.Colors.GREY_600,
                    ),
                ],
                spacing=2,
            ),
            ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Icon(
                            ft.Icons.INFO_OUTLINE,
                            color=ft.Colors.BLUE_700,
                        ),
                        ft.Text(
                            (
                                "Müşteriler bölümünde Favori butonuna "
                                "bastığınız kişiler burada gösterilir."
                            ),
                            size=13,
                            color=ft.Colors.BLUE_GREY_800,
                            expand=True,
                        ),
                    ],
                ),
                bgcolor=ft.Colors.BLUE_50,
                padding=12,
                border_radius=10,
            ),
        ]

        if favorite_customers:
            for customer in sorted(
                favorite_customers,
                key=lambda item: item["name"].lower(),
            ):
                controls.append(create_customer_card(customer))
        else:
            controls.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Icon(
                                ft.Icons.FAVORITE_BORDER,
                                size=70,
                                color=ft.Colors.GREY_400,
                            ),
                            ft.Text(
                                "Henüz favori müşteri yok.",
                                size=18,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                (
                                    "Müşteriler bölümüne gidip bir müşterinin "
                                    "Favori butonuna basın."
                                ),
                                text_align=ft.TextAlign.CENTER,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=40,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            )

        return controls

    # --------------------------------------------------
    # DÜKKANLAR
    # --------------------------------------------------

    def property_status_color(status: str):
        colors = {
            "Aktif": ft.Colors.GREEN_700,
            "Pasif": ft.Colors.GREY_600,
            "Satıldı": ft.Colors.BLUE_700,
            "Kiralandı": ft.Colors.PURPLE_700,
        }
        return colors.get(status, ft.Colors.BLUE_GREY_600)

    def refresh_properties_page():
        if selected_page != "Dükkanlar":
            return

        content_area.controls.clear()
        content_area.controls.extend(build_properties_page())
        page.update()

    def open_property_form(property_item=None):
        title_input = ft.TextField(
            label="İlan Başlığı",
            prefix_icon=ft.Icons.STORE,
            value=property_item["title"] if property_item else "",
        )

        listing_type_input = ft.Dropdown(
            label="İlan Türü",
            value=(
                property_item["listing_type"]
                if property_item
                else "Satılık"
            ),
            options=[
                ft.DropdownOption(key="Satılık", text="Satılık"),
                ft.DropdownOption(key="Kiralık", text="Kiralık"),
            ],
        )

        property_type_input = ft.Dropdown(
            label="Gayrimenkul Türü",
            value=(
                property_item["property_type"]
                if property_item
                else "Dükkan"
            ),
            options=[
                ft.DropdownOption(key="Dükkan", text="Dükkan"),
                ft.DropdownOption(key="Ofis", text="Ofis"),
                ft.DropdownOption(key="Mağaza", text="Mağaza"),
                ft.DropdownOption(key="Depo", text="Depo"),
                ft.DropdownOption(key="Arsa", text="Arsa"),
                ft.DropdownOption(key="Diğer", text="Diğer"),
            ],
        )

        price_input = ft.TextField(
            label="Fiyat",
            hint_text="Örnek: 6.750.000 TL",
            prefix_icon=ft.Icons.ATTACH_MONEY,
            value=property_item["price"] if property_item else "",
        )

        square_meter_input = ft.TextField(
            label="Metrekare",
            hint_text="Örnek: 95 m²",
            prefix_icon=ft.Icons.SQUARE_FOOT,
            value=property_item["square_meter"] if property_item else "",
        )

        district_input = ft.TextField(
            label="İlçe / Bölge",
            prefix_icon=ft.Icons.LOCATION_ON,
            value=property_item["district"] if property_item else "",
        )

        address_input = ft.TextField(
            label="Açık Adres",
            hint_text="Mahalle, cadde, sokak, bina no, ilçe ve şehir",
            prefix_icon=ft.Icons.MAP,
            value=property_item["address"] if property_item else "",
            multiline=True,
            min_lines=2,
            max_lines=3,
        )

        latitude_input = ft.TextField(
            value=(
                str(property_item["latitude"])
                if property_item and property_item["latitude"] is not None
                else ""
            ),
            visible=False,
        )

        longitude_input = ft.TextField(
            value=(
                str(property_item["longitude"])
                if property_item and property_item["longitude"] is not None
                else ""
            ),
            visible=False,
        )

        location_status_text = ft.Text(
            (
                f"Seçili konum: {latitude_input.value}, "
                f"{longitude_input.value}"
                if latitude_input.value and longitude_input.value
                else (
                    "Konum için açık adres girin veya "
                    "Haritadan Seç butonunu kullanın."
                )
            ),
            size=12,
            color=(
                ft.Colors.GREEN_700
                if latitude_input.value and longitude_input.value
                else ft.Colors.GREY_600
            ),
        )

        async def find_address_on_map(e):
            full_address = ", ".join(
                part
                for part in [
                    (address_input.value or "").strip(),
                    (district_input.value or "").strip(),
                    "Türkiye",
                ]
                if part
            )

            if not (address_input.value or "").strip():
                show_message(
                    "Önce açık adresi girin.",
                    ft.Colors.RED_700,
                )
                return

            e.control.disabled = True
            page.update()

            try:
                result = geocode_openstreetmap(full_address)
            except Exception as error:
                e.control.disabled = False
                page.update()
                show_message(
                    f"Adres aranamadı: {error}",
                    ft.Colors.RED_700,
                )
                return

            e.control.disabled = False

            if result is None:
                page.update()
                show_message(
                    "Adres bulunamadı. Mahalle, cadde, ilçe ve şehir bilgilerini kontrol edin.",
                    ft.Colors.ORANGE_700,
                )
                return

            latitude_input.value = str(result["latitude"])
            longitude_input.value = str(result["longitude"])

            if result["district"] and not (district_input.value or "").strip():
                district_input.value = result["district"]

            location_status_text.value = (
                f"Konum bulundu: {result['latitude']:.6f}, "
                f"{result['longitude']:.6f}"
            )
            location_status_text.color = ft.Colors.GREEN_700

            page.update()
            show_message(
                "Adres haritada bulundu.",
                ft.Colors.GREEN_700,
            )

        async def open_map_selector(e):
            selected_location = {
                "latitude": (
                    float(latitude_input.value)
                    if latitude_input.value
                    else 41.0082
                ),
                "longitude": (
                    float(longitude_input.value)
                    if longitude_input.value
                    else 28.9784
                ),
                "selected": bool(
                    latitude_input.value and longitude_input.value
                ),
            }

            selected_text = ft.Text(
                (
                    f"Seçili nokta: "
                    f"{selected_location['latitude']:.6f}, "
                    f"{selected_location['longitude']:.6f}"
                    if selected_location["selected"]
                    else "Haritada istediğiniz noktaya dokunun."
                ),
                size=13,
                weight=ft.FontWeight.BOLD,
            )

            marker_layer = ftm.MarkerLayer(markers=[])

            if selected_location["selected"]:
                marker_layer.markers = [
                    ftm.Marker(
                        coordinates=ftm.MapLatitudeLongitude(
                            selected_location["latitude"],
                            selected_location["longitude"],
                        ),
                        content=ft.Icon(
                            ft.Icons.LOCATION_ON,
                            color=ft.Colors.RED_700,
                            size=42,
                        ),
                    )
                ]

            async def map_tapped(event):
                selected_location["latitude"] = event.coordinates.latitude
                selected_location["longitude"] = event.coordinates.longitude
                selected_location["selected"] = True

                marker_layer.markers = [
                    ftm.Marker(
                        coordinates=ftm.MapLatitudeLongitude(
                            event.coordinates.latitude,
                            event.coordinates.longitude,
                        ),
                        content=ft.Icon(
                            ft.Icons.LOCATION_ON,
                            color=ft.Colors.RED_700,
                            size=42,
                        ),
                    )
                ]

                selected_text.value = (
                    f"Seçili nokta: "
                    f"{event.coordinates.latitude:.6f}, "
                    f"{event.coordinates.longitude:.6f}"
                )
                page.update()

            selector_map = ftm.Map(
                initial_center=ftm.MapLatitudeLongitude(
                    selected_location["latitude"],
                    selected_location["longitude"],
                ),
                initial_zoom=(
                    16 if selected_location["selected"] else 11
                ),
                interaction_configuration=ftm.InteractionConfiguration(
                    flags=ftm.InteractionFlag.ALL,
                ),
                on_tap=map_tapped,
                layers=[
                    ftm.TileLayer(
                        url_template=(
                            "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
                        ),
                        user_agent_package_name="com.kalememlak.app",
                    ),
                    marker_layer,
                    ftm.SimpleAttribution(
                        text="© OpenStreetMap contributors",
                    ),
                ],
                expand=True,
            )

            async def cancel_map_selection(event):
                page.pop_dialog()

            async def confirm_map_selection(event):
                if not selected_location["selected"]:
                    show_message(
                        "Haritada bir nokta seçmelisiniz.",
                        ft.Colors.ORANGE_700,
                    )
                    return

                latitude_input.value = str(
                    selected_location["latitude"]
                )
                longitude_input.value = str(
                    selected_location["longitude"]
                )

                location_status_text.value = (
                    f"Seçili konum: "
                    f"{selected_location['latitude']:.6f}, "
                    f"{selected_location['longitude']:.6f}"
                )
                location_status_text.color = ft.Colors.GREEN_700

                try:
                    reverse_result = reverse_geocode_openstreetmap(
                        selected_location["latitude"],
                        selected_location["longitude"],
                    )

                    if reverse_result["display_name"]:
                        address_input.value = reverse_result["display_name"]

                    if reverse_result["district"]:
                        district_input.value = reverse_result["district"]

                except Exception:
                    # Koordinat kaydedilir; adres çözümleme başarısız olsa da
                    # kullanıcı işlemi devam ettirebilir.
                    pass

                page.pop_dialog()
                page.update()

            map_dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text("Haritadan Konum Seç"),
                content=ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Text(
                                "Harita üzerinde dükkanın bulunduğu noktaya dokunun.",
                                color=ft.Colors.GREY_700,
                            ),
                            selected_text,
                            ft.Container(
                                content=selector_map,
                                height=500,
                                border_radius=12,
                                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                                border=ft.Border.all(
                                    1,
                                    ft.Colors.BLUE_GREY_200,
                                ),
                            ),
                        ],
                        tight=True,
                        spacing=10,
                    ),
                    width=760,
                    height=570,
                ),
                actions=[
                    ft.TextButton(
                        content=ft.Text("Vazgeç"),
                        on_click=cancel_map_selection,
                    ),
                    ft.Button(
                        content=ft.Row(
                            controls=[
                                ft.Icon(
                                    ft.Icons.CHECK,
                                    color=ft.Colors.WHITE,
                                ),
                                ft.Text(
                                    "Bu Konumu Kullan",
                                    color=ft.Colors.WHITE,
                                ),
                            ],
                            tight=True,
                        ),
                        bgcolor=ft.Colors.BLUE_700,
                        on_click=confirm_map_selection,
                    ),
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )

            page.show_dialog(map_dialog)

        find_address_button = ft.Button(
            content=ft.Row(
                controls=[
                    ft.Icon(ft.Icons.SEARCH),
                    ft.Text("Adresten Bul"),
                ],
                tight=True,
            ),
            on_click=find_address_on_map,
        )

        select_map_button = ft.Button(
            content=ft.Row(
                controls=[
                    ft.Icon(ft.Icons.MAP),
                    ft.Text("Haritadan Seç"),
                ],
                tight=True,
            ),
            on_click=open_map_selector,
        )

        employee_options = [
            ft.DropdownOption(
                key="",
                text="Personel seçilmedi",
            )
        ]

        for employee_item in employees:
            if employee_item["status"] == "Aktif":
                employee_options.append(
                    ft.DropdownOption(
                        key=str(employee_item["id"]),
                        text=(
                            f"{employee_item['name']} - "
                            f"{employee_item['position']}"
                        ),
                    )
                )

        assigned_employee_input = ft.Dropdown(
            label="İlgilenen Personel",
            value=(
                str(property_item["assigned_employee_id"])
                if property_item
                and property_item.get("assigned_employee_id") is not None
                else ""
            ),
            options=employee_options,
        )

        status_input = ft.Dropdown(
            label="Durum",
            value=property_item["status"] if property_item else "Aktif",
            options=[
                ft.DropdownOption(key="Aktif", text="Aktif"),
                ft.DropdownOption(key="Pasif", text="Pasif"),
                ft.DropdownOption(key="Satıldı", text="Satıldı"),
                ft.DropdownOption(key="Kiralandı", text="Kiralandı"),
            ],
        )

        note_input = ft.TextField(
            label="Dükkan Notu",
            prefix_icon=ft.Icons.NOTES,
            value=property_item["note"] if property_item else "",
            multiline=True,
            min_lines=2,
            max_lines=4,
        )

        async def close_form(e):
            page.pop_dialog()

        async def save_property(e):
            nonlocal properties

            title = (title_input.value or "").strip()
            listing_type = listing_type_input.value or "Satılık"
            property_type = property_type_input.value or "Dükkan"
            price = (price_input.value or "").strip()
            square_meter = (square_meter_input.value or "").strip()
            district = (district_input.value or "").strip()
            address = (address_input.value or "").strip()
            latitude_text = (latitude_input.value or "").strip().replace(",", ".")
            longitude_text = (longitude_input.value or "").strip().replace(",", ".")
            status = status_input.value or "Aktif"
            note = (note_input.value or "").strip()

            assigned_employee_id = None

            if assigned_employee_input.value:
                try:
                    assigned_employee_id = int(
                        assigned_employee_input.value
                    )
                except ValueError:
                    show_message(
                        "İlgilenen personel seçimi geçersiz.",
                        ft.Colors.RED_700,
                    )
                    return

            latitude = None
            longitude = None

            if latitude_text:
                try:
                    latitude = float(latitude_text)
                except ValueError:
                    show_message(
                        "Enlem sayısal olmalıdır.",
                        ft.Colors.RED_700,
                    )
                    return

            if longitude_text:
                try:
                    longitude = float(longitude_text)
                except ValueError:
                    show_message(
                        "Boylam sayısal olmalıdır.",
                        ft.Colors.RED_700,
                    )
                    return

            if latitude is not None and not -90 <= latitude <= 90:
                show_message(
                    "Enlem -90 ile 90 arasında olmalıdır.",
                    ft.Colors.RED_700,
                )
                return

            if longitude is not None and not -180 <= longitude <= 180:
                show_message(
                    "Boylam -180 ile 180 arasında olmalıdır.",
                    ft.Colors.RED_700,
                )
                return

            if not title:
                show_message(
                    "İlan başlığı zorunludur.",
                    ft.Colors.RED_700,
                )
                return

            # Enlem ve boylam kullanıcı için zorunlu değildir.
            # Konum iki yoldan belirlenebilir:
            # 1) Açık adres girilerek otomatik bulunur.
            # 2) Haritadan doğrudan nokta seçilir.
            if latitude is None or longitude is None:
                if address:
                    full_address = ", ".join(
                        part
                        for part in [
                            address,
                            district,
                            "Türkiye",
                        ]
                        if part
                    )

                    try:
                        result = geocode_openstreetmap(full_address)
                    except Exception as error:
                        show_message(
                            f"Adres konuma çevrilemedi: {error}",
                            ft.Colors.RED_700,
                        )
                        return

                    if result is None:
                        show_message(
                            (
                                "Adres bulunamadı. Adresi daha ayrıntılı yazın "
                                "veya Haritadan Seç butonunu kullanın."
                            ),
                            ft.Colors.ORANGE_700,
                        )
                        return

                    latitude = result["latitude"]
                    longitude = result["longitude"]

                    if not district and result["district"]:
                        district = result["district"]

                    latitude_input.value = str(latitude)
                    longitude_input.value = str(longitude)

                else:
                    show_message(
                        (
                            "Açık adres girin veya Haritadan Seç "
                            "butonuyla bir konum belirleyin."
                        ),
                        ft.Colors.ORANGE_700,
                    )
                    return

            property_data = {
                "title": title,
                "listing_type": listing_type,
                "property_type": property_type,
                "price": price,
                "square_meter": square_meter,
                "district": district,
                "address": address,
                "status": status,
                "note": note,
                "latitude": latitude,
                "longitude": longitude,
                "assigned_employee_id": assigned_employee_id,
            }

            try:
                if property_item:
                    update_property(
                        property_item["id"],
                        property_data,
                    )
                    log_event(
                        current_user_id,
                        current_user_name,
                        current_user_role,
                        "Dükkan güncellendi",
                        "Dükkan",
                        property_item["id"],
                        property_data["title"],
                    )
                    message = "Dükkan bilgileri güncellendi."
                else:
                    new_property_id = insert_property(property_data)
                    log_event(
                        current_user_id,
                        current_user_name,
                        current_user_role,
                        "Dükkan oluşturuldu",
                        "Dükkan",
                        new_property_id,
                        property_data["title"],
                    )
                    message = "Yeni dükkan eklendi."

                properties = load_properties()
            except sqlite3.Error as error:
                show_message(
                    f"Veritabanı hatası: {error}",
                    ft.Colors.RED_700,
                )
                return

            page.pop_dialog()
            refresh_properties_page()
            show_message(message, ft.Colors.GREEN_700)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(
                "Dükkanı Düzenle" if property_item else "Yeni Dükkan"
            ),
            content=ft.Container(
                content=ft.Column(
                    controls=[
                        title_input,
                        listing_type_input,
                        property_type_input,
                        price_input,
                        square_meter_input,
                        district_input,
                        address_input,
                        ft.Row(
                            controls=[
                                select_map_button,
                                find_address_button,
                            ],
                            wrap=True,
                        ),
                        location_status_text,
                        latitude_input,
                        longitude_input,
                        assigned_employee_input,
                        status_input,
                        note_input,
                    ],
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=12,
                ),
                width=500,
                height=640,
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("İptal"),
                    on_click=close_form,
                ),
                ft.Button(
                    content=ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.SAVE,
                                color=ft.Colors.WHITE,
                            ),
                            ft.Text(
                                "Kaydet",
                                color=ft.Colors.WHITE,
                            ),
                        ],
                        tight=True,
                    ),
                    bgcolor=ft.Colors.BLUE_700,
                    on_click=save_property,
                ),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )

        page.show_dialog(dialog)

    def confirm_delete_property(property_item):
        async def cancel_delete(e):
            page.pop_dialog()

        async def delete_property(e):
            nonlocal properties

            try:
                delete_property_from_database(property_item["id"])
                log_event(
                    current_user_id,
                    current_user_name,
                    current_user_role,
                    "Dükkan silindi",
                    "Dükkan",
                    property_item["id"],
                    property_item.get("title", ""),
                )
                properties = load_properties()
            except sqlite3.Error as error:
                page.pop_dialog()
                show_message(
                    f"Veritabanı hatası: {error}",
                    ft.Colors.RED_700,
                )
                return

            page.pop_dialog()
            refresh_properties_page()
            show_message("Dükkan silindi.", ft.Colors.RED_700)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Dükkanı Sil"),
            content=ft.Text(
                f"{property_item['title']} isimli ilan silinsin mi?"
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("Vazgeç"),
                    on_click=cancel_delete,
                ),
                ft.Button(
                    content=ft.Text(
                        "Sil",
                        color=ft.Colors.WHITE,
                    ),
                    bgcolor=ft.Colors.RED_700,
                    on_click=delete_property,
                ),
            ],
        )

        page.show_dialog(dialog)

    def create_property_card(property_item):
        async def edit_click(e):
            open_property_form(property_item)

        async def delete_click(e):
            confirm_delete_property(property_item)

        price_text = property_item["price"] or "Fiyat belirtilmedi"
        area_text = (
            property_item["square_meter"] or "Metrekare belirtilmedi"
        )
        address_text = property_item["address"] or "Adres belirtilmedi"
        note_text = property_item["note"] or "Not eklenmedi"

        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.Container(
                                content=ft.Icon(
                                    ft.Icons.STORE,
                                    color=ft.Colors.WHITE,
                                    size=26,
                                ),
                                width=48,
                                height=48,
                                bgcolor=ft.Colors.BLUE_700,
                                border_radius=12,
                                alignment=ft.Alignment.CENTER,
                            ),
                            ft.Column(
                                controls=[
                                    ft.Text(
                                        property_item["title"],
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        (
                                            f"{property_item['listing_type']} • "
                                            f"{property_item['property_type']}"
                                        ),
                                        size=12,
                                        color=ft.Colors.GREY_600,
                                    ),
                                ],
                                expand=True,
                                spacing=2,
                            ),
                            ft.Container(
                                content=ft.Text(
                                    property_item["status"],
                                    size=11,
                                    color=ft.Colors.WHITE,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                bgcolor=property_status_color(
                                    property_item["status"]
                                ),
                                border_radius=20,
                                padding=ft.Padding.symmetric(
                                    horizontal=10,
                                    vertical=5,
                                ),
                            ),
                        ],
                    ),
                    ft.Divider(),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.ATTACH_MONEY,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                price_text,
                                size=14,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Icon(
                                ft.Icons.SQUARE_FOOT,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(area_text, size=13),
                        ],
                        wrap=True,
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.LOCATION_ON,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                property_item["district"],
                                size=13,
                                weight=ft.FontWeight.BOLD,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.MAP,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                address_text,
                                size=13,
                                expand=True,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.NOTES,
                                size=18,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                note_text,
                                size=12,
                                color=ft.Colors.GREY_600,
                                expand=True,
                            ),
                        ],
                    ),
                    ft.Row(
                        controls=[
                            ft.TextButton(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(ft.Icons.EDIT, size=18),
                                        ft.Text("Düzenle"),
                                    ],
                                    tight=True,
                                ),
                                on_click=edit_click,
                            ),
                            ft.TextButton(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(ft.Icons.DELETE, size=18),
                                        ft.Text("Sil"),
                                    ],
                                    tight=True,
                                ),
                                on_click=delete_click,
                                style=ft.ButtonStyle(
                                    color=ft.Colors.RED_700,
                                ),
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.END,
                    ),
                ],
                spacing=8,
            ),
            bgcolor=ft.Colors.WHITE,
            padding=15,
            border_radius=12,
            shadow=ft.BoxShadow(
                blur_radius=8,
                color=ft.Colors.with_opacity(
                    0.08,
                    ft.Colors.BLACK,
                ),
                offset=ft.Offset(0, 3),
            ),
        )

    def build_properties_page():
        async def add_property_click(e):
            open_property_form()

        async def search_changed(e):
            nonlocal property_search_query
            property_search_query = (
                e.control.value or ""
            ).strip().lower()
            refresh_properties_page()

        active_count = sum(
            1 for item in properties
            if item["status"] == "Aktif"
        )
        sale_count = sum(
            1 for item in properties
            if item["listing_type"] == "Satılık"
        )
        rent_count = sum(
            1 for item in properties
            if item["listing_type"] == "Kiralık"
        )

        filtered_properties = properties

        if property_search_query:
            filtered_properties = [
                item
                for item in properties
                if property_search_query in item["title"].lower()
                or property_search_query in item["district"].lower()
                or property_search_query in item["listing_type"].lower()
                or property_search_query in item["property_type"].lower()
                or property_search_query in item["status"].lower()
                or property_search_query
                in (
                    item.get("assigned_employee_name")
                    or ""
                ).lower()
            ]

        search_input = ft.TextField(
            label="Dükkan ara",
            hint_text="Başlık, bölge, tür veya durum",
            prefix_icon=ft.Icons.SEARCH,
            value=property_search_query,
            on_change=search_changed,
        )

        controls = [
            ft.Row(
                controls=[
                    ft.Column(
                        controls=[
                            ft.Text(
                                "Dükkan Yönetimi",
                                size=20,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                f"Toplam {len(properties)} ilan",
                                size=13,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        spacing=2,
                    ),
                    ft.Button(
                        content=ft.Row(
                            controls=[
                                ft.Icon(
                                    ft.Icons.ADD_BUSINESS,
                                    color=ft.Colors.WHITE,
                                ),
                                ft.Text(
                                    "Yeni Dükkan",
                                    color=ft.Colors.WHITE,
                                    weight=ft.FontWeight.BOLD,
                                ),
                            ],
                            tight=True,
                        ),
                        bgcolor=ft.Colors.BLUE_700,
                        on_click=add_property_click,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            ft.ResponsiveRow(
                controls=[
                    create_stat_card(
                        "Aktif",
                        str(active_count),
                        ft.Icons.CHECK_CIRCLE,
                        ft.Colors.GREEN_700,
                    ),
                    create_stat_card(
                        "Satılık",
                        str(sale_count),
                        ft.Icons.SELL,
                        ft.Colors.BLUE_700,
                    ),
                    create_stat_card(
                        "Kiralık",
                        str(rent_count),
                        ft.Icons.KEY,
                        ft.Colors.ORANGE_700,
                    ),
                ],
                spacing=10,
                run_spacing=10,
            ),
            search_input,
        ]

        if filtered_properties:
            for property_item in sorted(
                filtered_properties,
                key=lambda item: item["title"].lower(),
            ):
                controls.append(
                    create_property_card(property_item)
                )
        else:
            controls.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Icon(
                                ft.Icons.STORE_MALL_DIRECTORY,
                                size=70,
                                color=ft.Colors.GREY_400,
                            ),
                            ft.Text(
                                "Dükkan bulunamadı.",
                                size=18,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                (
                                    "Arama kelimesini değiştirin veya "
                                    "yeni dükkan ekleyin."
                                ),
                                text_align=ft.TextAlign.CENTER,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=40,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            )

        return controls

    # --------------------------------------------------
    # DÜKKAN HARİTASI
    # --------------------------------------------------

    def build_property_map_page():
        mappable_properties = [
            item
            for item in properties
            if item.get("latitude") is not None
            and item.get("longitude") is not None
        ]

        if ftm is None:
            return [
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Icon(
                                ft.Icons.MAP,
                                size=70,
                                color=ft.Colors.ORANGE_700,
                            ),
                            ft.Text(
                                "OpenStreetMap paketi kurulu değil.",
                                size=20,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                "Terminalde şu komutu çalıştırın:",
                                color=ft.Colors.GREY_700,
                            ),
                            ft.Container(
                                content=ft.Text(
                                    "pip install flet-map",
                                    selectable=True,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                bgcolor=ft.Colors.GREY_200,
                                padding=12,
                                border_radius=8,
                            ),
                            ft.Text(
                                "Kurulumdan sonra uygulamayı yeniden başlatın.",
                                color=ft.Colors.GREY_600,
                                text_align=ft.TextAlign.CENTER,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=12,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=35,
                    border_radius=14,
                )
            ]

        async def close_detail_dialog(e):
            page.pop_dialog()

        async def marker_click(e):
            property_id = e.control.data

            property_item = next(
                (
                    item
                    for item in properties
                    if item["id"] == property_id
                ),
                None,
            )

            if property_item is None:
                return

            detail_dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text(property_item["title"]),
                content=ft.Column(
                    controls=[
                        ft.Text(
                            (
                                f"{property_item['listing_type']} • "
                                f"{property_item['property_type']}"
                            ),
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(
                            f"Fiyat: "
                            f"{property_item['price'] or 'Belirtilmedi'}"
                        ),
                        ft.Text(
                            f"Metrekare: "
                            f"{property_item['square_meter'] or 'Belirtilmedi'}"
                        ),
                        ft.Text(
                            f"Konum: {property_item['district']}"
                        ),
                        ft.Text(
                            property_item["address"] or "Adres belirtilmedi"
                        ),
                        ft.Text(
                            (
                                f"Koordinat: "
                                f"{property_item['latitude']}, "
                                f"{property_item['longitude']}"
                            ),
                            size=12,
                            color=ft.Colors.GREY_600,
                        ),
                        ft.Text(
                            f"Durum: {property_item['status']}"
                        ),
                    ],
                    tight=True,
                    spacing=8,
                ),
                actions=[
                    ft.TextButton(
                        content=ft.Text("Kapat"),
                        on_click=close_detail_dialog,
                    ),
                ],
            )

            page.show_dialog(detail_dialog)

        if mappable_properties:
            center_latitude = sum(
                item["latitude"]
                for item in mappable_properties
            ) / len(mappable_properties)

            center_longitude = sum(
                item["longitude"]
                for item in mappable_properties
            ) / len(mappable_properties)
        else:
            center_latitude = 41.0082
            center_longitude = 28.9784

        markers = []

        for item in mappable_properties:
            marker_color = (
                ft.Colors.GREEN_700
                if item["status"] == "Aktif"
                else ft.Colors.RED_700
            )

            markers.append(
                ftm.Marker(
                    coordinates=ftm.MapLatitudeLongitude(
                        item["latitude"],
                        item["longitude"],
                    ),
                    content=ft.IconButton(
                        icon=ft.Icons.LOCATION_ON,
                        icon_color=marker_color,
                        icon_size=38,
                        tooltip=item["title"],
                        data=item["id"],
                        on_click=marker_click,
                    ),
                )
            )

        osm_map = ftm.Map(
            initial_center=ftm.MapLatitudeLongitude(
                center_latitude,
                center_longitude,
            ),
            initial_zoom=(
                12
                if len(mappable_properties) <= 1
                else 10
            ),
            interaction_configuration=ftm.InteractionConfiguration(
                flags=ftm.InteractionFlag.ALL,
            ),
            layers=[
                ftm.TileLayer(
                    url_template=(
                        "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
                    ),
                    user_agent_package_name="com.kalememlak.app",
                ),
                ftm.MarkerLayer(
                    markers=markers,
                ),
                ftm.SimpleAttribution(
                    text="© OpenStreetMap contributors",
                ),
            ],
            expand=True,
        )

        property_list = ft.Column(
            controls=[],
            spacing=8,
        )

        if mappable_properties:
            for item in sorted(
                mappable_properties,
                key=lambda data: data["title"].lower(),
            ):
                property_list.controls.append(
                    ft.Container(
                        content=ft.Row(
                            controls=[
                                ft.Icon(
                                    ft.Icons.LOCATION_ON,
                                    color=(
                                        ft.Colors.GREEN_700
                                        if item["status"] == "Aktif"
                                        else ft.Colors.RED_700
                                    ),
                                ),
                                ft.Column(
                                    controls=[
                                        ft.Text(
                                            item["title"],
                                            weight=ft.FontWeight.BOLD,
                                        ),
                                        ft.Text(
                                            (
                                                f"{item['district']} • "
                                                f"{item['latitude']}, "
                                                f"{item['longitude']}"
                                            ),
                                            size=12,
                                            color=ft.Colors.GREY_600,
                                        ),
                                    ],
                                    spacing=2,
                                    expand=True,
                                ),
                            ],
                        ),
                        bgcolor=ft.Colors.WHITE,
                        padding=12,
                        border_radius=10,
                    )
                )
        else:
            property_list.controls.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Icon(
                                ft.Icons.LOCATION_OFF,
                                size=64,
                                color=ft.Colors.GREY_400,
                            ),
                            ft.Text(
                                "Haritada gösterilecek dükkan yok.",
                                size=18,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                (
                                    "Dükkanlar bölümünden bir kaydı "
                                    "düzenleyip enlem ve boylam ekleyin."
                                ),
                                text_align=ft.TextAlign.CENTER,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=35,
                    border_radius=12,
                )
            )

        return [
            ft.Column(
                controls=[
                    ft.Text(
                        "Dükkan Haritası",
                        size=20,
                        weight=ft.FontWeight.BOLD,
                    ),
                    ft.Text(
                        (
                            f"Koordinatı bulunan "
                            f"{len(mappable_properties)} dükkan gösteriliyor."
                        ),
                        size=13,
                        color=ft.Colors.GREY_600,
                    ),
                ],
                spacing=2,
            ),
            ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Icon(
                            ft.Icons.INFO_OUTLINE,
                            color=ft.Colors.BLUE_700,
                        ),
                        ft.Text(
                            (
                                "Harita OpenStreetMap kullanır. "
                                "Dükkan konumlarını eklemek için "
                                "enlem ve boylam girin."
                            ),
                            size=13,
                            color=ft.Colors.BLUE_GREY_800,
                            expand=True,
                        ),
                    ],
                ),
                bgcolor=ft.Colors.BLUE_50,
                padding=12,
                border_radius=10,
            ),
            ft.Container(
                content=osm_map,
                height=560,
                border_radius=16,
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                border=ft.Border.all(
                    1,
                    ft.Colors.BLUE_GREY_200,
                ),
            ),
            ft.Text(
                "Haritadaki Dükkanlar",
                size=18,
                weight=ft.FontWeight.BOLD,
            ),
            property_list,
        ]

    # --------------------------------------------------
    # DOKÜMANLAR
    # --------------------------------------------------

    def refresh_documents_page():
        if selected_page != "Dokümanlar":
            return
        content_area.controls.clear()
        content_area.controls.extend(build_documents_page())
        page.update()

    def open_document_form(document=None):
        title_input = ft.TextField(
            label="Doküman Başlığı",
            prefix_icon=ft.Icons.DESCRIPTION,
            value=document["title"] if document else "",
        )
        type_input = ft.Dropdown(
            label="Doküman Türü",
            value=document["document_type"] if document else "Sözleşme",
            options=[
                ft.DropdownOption(key="Tapu", text="Tapu"),
                ft.DropdownOption(key="Sözleşme", text="Sözleşme"),
                ft.DropdownOption(key="Ruhsat", text="Ruhsat"),
                ft.DropdownOption(key="Ekspertiz", text="Ekspertiz"),
                ft.DropdownOption(key="Kimlik", text="Kimlik"),
                ft.DropdownOption(key="Diğer", text="Diğer"),
            ],
        )
        related_input = ft.TextField(
            label="İlişkili Müşteri / Dükkan",
            prefix_icon=ft.Icons.LINK,
            value=document["related_to"] if document else "",
        )
        path_input = ft.TextField(
            label="Dosya Yolu / Dosya Adı",
            prefix_icon=ft.Icons.ATTACH_FILE,
            value=document["file_path"] if document else "",
            read_only=True,
        )

        selected_source_file = {"path": None}

        async def choose_document_file(e):
            try:
                root = tk.Tk()
                root.withdraw()
                root.attributes("-topmost", True)

                selected_path = filedialog.askopenfilename(
                    title="Doküman Seç",
                    filetypes=[
                        (
                            "Desteklenen Dosyalar",
                            "*.pdf *.doc *.docx *.xls *.xlsx "
                            "*.jpg *.jpeg *.png *.txt",
                        ),
                        ("PDF Dosyaları", "*.pdf"),
                        ("Word Dosyaları", "*.doc *.docx"),
                        ("Excel Dosyaları", "*.xls *.xlsx"),
                        ("Görseller", "*.jpg *.jpeg *.png"),
                        ("Tüm Dosyalar", "*.*"),
                    ],
                )

                root.destroy()

                if not selected_path:
                    return

                selected_source_file["path"] = selected_path
                path_input.value = Path(selected_path).name
                page.update()

                show_message(
                    "Dosya seçildi. Kaydet butonuna basın.",
                    ft.Colors.GREEN_700,
                )

            except Exception as error:
                show_message(
                    f"Dosya seçilemedi: {error}",
                    ft.Colors.RED_700,
                )

        choose_file_button = ft.Button(
            content=ft.Row(
                controls=[
                    ft.Icon(ft.Icons.UPLOAD_FILE),
                    ft.Text("Bilgisayardan Dosya Seç"),
                ],
                tight=True,
            ),
            on_click=choose_document_file,
        )
        date_input = ft.TextField(
            label="Doküman Tarihi",
            hint_text="10.07.2026",
            prefix_icon=ft.Icons.CALENDAR_MONTH,
            value=document["document_date"] if document else "",
        )
        note_input = ft.TextField(
            label="Not",
            prefix_icon=ft.Icons.NOTES,
            value=document["note"] if document else "",
            multiline=True,
            min_lines=2,
            max_lines=4,
        )

        async def close_form(e):
            page.pop_dialog()

        async def save_document(e):
            nonlocal documents

            title = (title_input.value or "").strip()
            document_date = (date_input.value or "").strip()

            if not title:
                show_message("Doküman başlığı zorunludur.", ft.Colors.RED_700)
                return

            if document_date:
                try:
                    datetime.strptime(document_date, "%d.%m.%Y")
                except ValueError:
                    show_message(
                        "Tarih 10.07.2026 biçiminde olmalıdır.",
                        ft.Colors.RED_700,
                    )
                    return

            saved_file_path = (path_input.value or "").strip()

            if selected_source_file["path"]:
                try:
                    source_file = Path(selected_source_file["path"])
                    destination = DOCUMENTS_DIR / source_file.name

                    counter = 1
                    while destination.exists():
                        destination = (
                            DOCUMENTS_DIR
                            / f"{source_file.stem}_{counter}{source_file.suffix}"
                        )
                        counter += 1

                    shutil.copy2(source_file, destination)
                    saved_file_path = str(destination)

                except Exception as error:
                    show_message(
                        f"Dosya kopyalanamadı: {error}",
                        ft.Colors.RED_700,
                    )
                    return

            elif document and document["file_path"]:
                saved_file_path = document["file_path"]

            data = {
                "title": title,
                "document_type": type_input.value or "Sözleşme",
                "related_to": (related_input.value or "").strip(),
                "file_path": saved_file_path,
                "note": (note_input.value or "").strip(),
                "document_date": document_date,
            }

            try:
                if document:
                    update_document(document["id"], data)
                    message = "Doküman güncellendi."
                else:
                    insert_document(data)
                    message = "Doküman eklendi."
                documents = load_documents()
            except sqlite3.Error as error:
                show_message(
                    f"Veritabanı hatası: {error}",
                    ft.Colors.RED_700,
                )
                return

            page.pop_dialog()
            refresh_documents_page()
            show_message(message, ft.Colors.GREEN_700)

        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text(
                    "Dokümanı Düzenle" if document else "Yeni Doküman"
                ),
                content=ft.Container(
                    content=ft.Column(
                        controls=[
                            title_input,
                            type_input,
                            related_input,
                            path_input,
                            choose_file_button,
                            date_input,
                            note_input,
                        ],
                        tight=True,
                        scroll=ft.ScrollMode.AUTO,
                        spacing=12,
                    ),
                    width=500,
                    height=480,
                ),
                actions=[
                    ft.TextButton(
                        content=ft.Text("İptal"),
                        on_click=close_form,
                    ),
                    ft.Button(
                        content=ft.Text("Kaydet", color=ft.Colors.WHITE),
                        bgcolor=ft.Colors.BLUE_700,
                        on_click=save_document,
                    ),
                ],
            )
        )

    def confirm_delete_document(document):
        async def cancel_delete(e):
            page.pop_dialog()

        async def delete_document(e):
            nonlocal documents
            try:
                file_path = (document["file_path"] or "").strip()

                delete_document_from_database(document["id"])

                if file_path:
                    stored_file = Path(file_path)

                    if (
                        stored_file.exists()
                        and DOCUMENTS_DIR in stored_file.parents
                    ):
                        stored_file.unlink()

                documents = load_documents()
            except sqlite3.Error as error:
                page.pop_dialog()
                show_message(
                    f"Veritabanı hatası: {error}",
                    ft.Colors.RED_700,
                )
                return
            page.pop_dialog()
            refresh_documents_page()
            show_message("Doküman silindi.", ft.Colors.RED_700)

        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("Dokümanı Sil"),
                content=ft.Text(
                    f"{document['title']} isimli doküman silinsin mi?"
                ),
                actions=[
                    ft.TextButton(
                        content=ft.Text("Vazgeç"),
                        on_click=cancel_delete,
                    ),
                    ft.Button(
                        content=ft.Text("Sil", color=ft.Colors.WHITE),
                        bgcolor=ft.Colors.RED_700,
                        on_click=delete_document,
                    ),
                ],
            )
        )

    def create_document_card(document):
        async def edit_click(e):
            open_document_form(document)

        async def delete_click(e):
            confirm_delete_document(document)

        async def open_file_click(e):
            file_path = (document["file_path"] or "").strip()

            if not file_path:
                show_message(
                    "Bu dokümana bağlı dosya bulunmuyor.",
                    ft.Colors.ORANGE_700,
                )
                return

            path = Path(file_path)

            if not path.exists():
                show_message(
                    "Dosya bilgisayarda bulunamadı.",
                    ft.Colors.RED_700,
                )
                return

            try:
                os.startfile(str(path))
            except Exception as error:
                show_message(
                    f"Dosya açılamadı: {error}",
                    ft.Colors.RED_700,
                )

        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.DESCRIPTION,
                                size=34,
                                color=ft.Colors.BLUE_700,
                            ),
                            ft.Column(
                                controls=[
                                    ft.Text(
                                        document["title"],
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        document["document_type"],
                                        size=12,
                                        color=ft.Colors.GREY_600,
                                    ),
                                ],
                                expand=True,
                                spacing=2,
                            ),
                            ft.Text(
                                document["document_date"] or "Tarih yok",
                                size=12,
                            ),
                        ],
                    ),
                    ft.Divider(),
                    ft.Text(
                        f"İlişkili: "
                        f"{document['related_to'] or 'Belirtilmedi'}"
                    ),
                    ft.Text(
                        f"Dosya: "
                        f"{document['file_path'] or 'Belirtilmedi'}",
                        size=12,
                    ),
                    ft.Text(
                        document["note"] or "Not eklenmedi",
                        size=12,
                        color=ft.Colors.GREY_600,
                    ),
                    ft.Row(
                        controls=[
                            ft.TextButton(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(ft.Icons.OPEN_IN_NEW, size=18),
                                        ft.Text("Dosyayı Aç"),
                                    ],
                                    tight=True,
                                ),
                                on_click=open_file_click,
                            ),
                            ft.TextButton(
                                content=ft.Text("Düzenle"),
                                on_click=edit_click,
                            ),
                            ft.TextButton(
                                content=ft.Text("Sil"),
                                on_click=delete_click,
                                style=ft.ButtonStyle(
                                    color=ft.Colors.RED_700
                                ),
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.END,
                    ),
                ],
                spacing=8,
            ),
            bgcolor=ft.Colors.WHITE,
            padding=15,
            border_radius=12,
        )

    def build_documents_page():
        async def add_click(e):
            open_document_form()

        async def search_changed(e):
            nonlocal document_search_query
            document_search_query = (
                e.control.value or ""
            ).strip().lower()
            refresh_documents_page()

        filtered = documents
        if document_search_query:
            filtered = [
                item
                for item in documents
                if document_search_query in item["title"].lower()
                or document_search_query in item["document_type"].lower()
                or document_search_query in item["related_to"].lower()
            ]

        controls = [
            ft.Row(
                controls=[
                    ft.Column(
                        controls=[
                            ft.Text(
                                "Doküman Yönetimi",
                                size=20,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                f"Toplam {len(documents)} doküman",
                                size=13,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        spacing=2,
                    ),
                    ft.Button(
                        content=ft.Row(
                            controls=[
                                ft.Icon(
                                    ft.Icons.NOTE_ADD,
                                    color=ft.Colors.WHITE,
                                ),
                                ft.Text(
                                    "Yeni Doküman",
                                    color=ft.Colors.WHITE,
                                ),
                            ],
                            tight=True,
                        ),
                        bgcolor=ft.Colors.BLUE_700,
                        on_click=add_click,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            ft.TextField(
                label="Doküman ara",
                prefix_icon=ft.Icons.SEARCH,
                value=document_search_query,
                on_change=search_changed,
            ),
        ]

        if filtered:
            controls.extend(create_document_card(item) for item in filtered)
        else:
            controls.append(
                ft.Container(
                    content=ft.Text(
                        "Doküman bulunamadı.",
                        size=18,
                        weight=ft.FontWeight.BOLD,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=35,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            )

        return controls

    # --------------------------------------------------
    # RAPORLAR
    # --------------------------------------------------

    def report_box(title, items):
        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Text(
                        title,
                        size=18,
                        weight=ft.FontWeight.BOLD,
                    ),
                    ft.Divider(),
                    *[
                        ft.Row(
                            controls=[
                                ft.Text(label, expand=True),
                                ft.Text(
                                    str(value),
                                    weight=ft.FontWeight.BOLD,
                                    color=ft.Colors.BLUE_700,
                                ),
                            ],
                        )
                        for label, value in items
                    ],
                ],
                spacing=10,
            ),
            bgcolor=ft.Colors.WHITE,
            padding=16,
            border_radius=12,
        )

    def build_reports_page():
        nonlocal customers
        nonlocal properties
        nonlocal documents

        # Veritabanındaki son kayıtları yeniden yükle.
        customers = load_customers()
        properties = load_properties()
        documents = load_documents()

        active_customers = sum(
            1 for item in customers
            if item["status"] == "Aktif"
        )
        potential_customers = sum(
            1 for item in customers
            if item["status"] == "Potansiyel"
        )
        passive_customers = sum(
            1 for item in customers
            if item["status"] == "Pasif"
        )
        favorite_customers = sum(
            1 for item in customers
            if bool(item.get("favorite", 0))
        )

        active_properties = sum(
            1 for item in properties
            if item["status"] == "Aktif"
        )
        passive_properties = sum(
            1 for item in properties
            if item["status"] == "Pasif"
        )
        sold_properties = sum(
            1 for item in properties
            if item["status"] == "Satıldı"
        )
        rented_properties = sum(
            1 for item in properties
            if item["status"] == "Kiralandı"
        )
        sale_listings = sum(
            1 for item in properties
            if item["listing_type"] == "Satılık"
        )
        rent_listings = sum(
            1 for item in properties
            if item["listing_type"] == "Kiralık"
        )

        waiting_appointments = sum(
            1 for item in appointments
            if item["status"] == "Bekliyor"
        )
        approved_appointments = sum(
            1 for item in appointments
            if item["status"] == "Onaylandı"
        )
        completed_appointments = sum(
            1 for item in appointments
            if item["status"] == "Tamamlandı"
        )
        cancelled_appointments = sum(
            1 for item in appointments
            if item["status"] == "İptal Edildi"
        )

        conversion_rate = (
            round(
                completed_appointments
                / len(appointments)
                * 100,
                1,
            )
            if appointments
            else 0
        )

        active_employees = sum(
            1 for item in employees
            if item["status"] == "Aktif"
        )
        passive_employees = len(employees) - active_employees

        district_counts = {}
        for item in properties:
            district = (item["district"] or "Belirtilmedi").strip()
            district_counts[district] = district_counts.get(district, 0) + 1

        top_districts = sorted(
            district_counts.items(),
            key=lambda item: (-item[1], item[0].lower()),
        )[:5]

        property_type_counts = {}
        for item in properties:
            property_type = (
                item["property_type"] or "Belirtilmedi"
            ).strip()
            property_type_counts[property_type] = (
                property_type_counts.get(property_type, 0) + 1
            )

        top_property_types = sorted(
            property_type_counts.items(),
            key=lambda item: (-item[1], item[0].lower()),
        )

        document_type_counts = {}
        for item in documents:
            document_type = (
                item["document_type"] or "Diğer"
            ).strip()
            document_type_counts[document_type] = (
                document_type_counts.get(document_type, 0) + 1
            )

        async def export_report_csv(e):
            try:
                root = tk.Tk()
                root.withdraw()
                root.attributes("-topmost", True)

                default_name = (
                    "kalem_emlak_genel_rapor_"
                    f"{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
                )

                selected_path = filedialog.asksaveasfilename(
                    title="Raporu Kaydet",
                    defaultextension=".csv",
                    initialfile=default_name,
                    filetypes=[
                        ("CSV Dosyası", "*.csv"),
                        ("Tüm Dosyalar", "*.*"),
                    ],
                )

                root.destroy()

                if not selected_path:
                    return

                rows = [
                    ["KALEM EMLAK GENEL RAPORU"],
                    [
                        "Rapor Tarihi",
                        datetime.now().strftime("%d.%m.%Y %H:%M"),
                    ],
                    [],
                    ["MÜŞTERİ RAPORU"],
                    ["Toplam müşteri", len(customers)],
                    ["Aktif müşteri", active_customers],
                    ["Potansiyel müşteri", potential_customers],
                    ["Pasif müşteri", passive_customers],
                    ["Yakın / favori müşteri", favorite_customers],
                    [],
                    ["DÜKKAN RAPORU"],
                    ["Toplam ilan", len(properties)],
                    ["Aktif ilan", active_properties],
                    ["Pasif ilan", passive_properties],
                    ["Satılık ilan", sale_listings],
                    ["Kiralık ilan", rent_listings],
                    ["Satılan", sold_properties],
                    ["Kiralanan", rented_properties],
                    [],
                    ["RANDEVU RAPORU"],
                    ["Toplam randevu", len(appointments)],
                    ["Bekleyen", waiting_appointments],
                    ["Onaylanan", approved_appointments],
                    ["Tamamlanan", completed_appointments],
                    ["İptal edilen", cancelled_appointments],
                    ["Dönüşüm oranı", f"%{conversion_rate}"],
                    [],
                    ["ÇALIŞAN RAPORU"],
                    ["Toplam çalışan", len(employees)],
                    ["Aktif çalışan", active_employees],
                    ["Pasif çalışan", passive_employees],
                    [],
                    ["DOKÜMAN RAPORU"],
                    ["Toplam doküman", len(documents)],
                    [
                        "İlişkili doküman",
                        sum(
                            1
                            for item in documents
                            if item["related_to"]
                        ),
                    ],
                    [],
                    ["BÖLGE DAĞILIMI"],
                ]

                for district, count in top_districts:
                    rows.append([district, count])

                rows.append([])
                rows.append(["GAYRİMENKUL TÜRLERİ"])

                for property_type, count in top_property_types:
                    rows.append([property_type, count])

                with open(
                    selected_path,
                    "w",
                    newline="",
                    encoding="utf-8-sig",
                ) as csv_file:
                    writer = csv.writer(csv_file, delimiter=";")
                    writer.writerows(rows)

                show_message(
                    "Rapor CSV olarak kaydedildi.",
                    ft.Colors.GREEN_700,
                )

            except Exception as error:
                show_message(
                    f"Rapor kaydedilemedi: {error}",
                    ft.Colors.RED_700,
                )

        async def refresh_report(e):
            content_area.controls.clear()
            content_area.controls.extend(build_reports_page())
            page.update()

            show_message(
                "Raporlar güncellendi.",
                ft.Colors.GREEN_700,
            )

        def create_distribution_box(
            title,
            values,
            total,
        ):
            controls = [
                ft.Text(
                    title,
                    size=18,
                    weight=ft.FontWeight.BOLD,
                ),
                ft.Divider(),
            ]

            for label, value, color in values:
                ratio = value / total if total else 0

                controls.extend(
                    [
                        ft.Row(
                            controls=[
                                ft.Text(label, expand=True),
                                ft.Text(
                                    str(value),
                                    weight=ft.FontWeight.BOLD,
                                ),
                                ft.Text(
                                    f"%{round(ratio * 100, 1)}",
                                    size=12,
                                    color=ft.Colors.GREY_600,
                                ),
                            ],
                        ),
                        ft.ProgressBar(
                            value=ratio,
                            color=color,
                            bgcolor=ft.Colors.GREY_200,
                            height=8,
                        ),
                    ]
                )

            return ft.Container(
                content=ft.Column(
                    controls=controls,
                    spacing=8,
                ),
                bgcolor=ft.Colors.WHITE,
                padding=16,
                border_radius=12,
                col={"xs": 12, "md": 6},
            )

        report_controls = [
            ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Image(
                            src="kalem_logo_v2.png",
                            width=105,
                            height=65,
                            fit="contain",
                        ),
                        ft.Column(
                            controls=[
                                ft.Text(
                                    "Kalem Emlak",
                                    size=20,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                ft.Text(
                                    "Genel Yönetim Raporu",
                                    size=13,
                                    color=ft.Colors.GREY_600,
                                ),
                            ],
                            spacing=2,
                        ),
                    ],
                ),
                bgcolor=ft.Colors.WHITE,
                padding=14,
                border_radius=12,
            ),
            ft.Row(
                controls=[
                    ft.Column(
                        controls=[
                            ft.Text(
                                "Genel Raporlar",
                                size=20,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                (
                                    "Son güncelleme: "
                                    f"{datetime.now().strftime('%d.%m.%Y %H:%M')}"
                                ),
                                size=13,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        spacing=2,
                    ),
                    ft.Row(
                        controls=[
                            ft.Button(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(ft.Icons.REFRESH),
                                        ft.Text("Yenile"),
                                    ],
                                    tight=True,
                                ),
                                on_click=refresh_report,
                            ),
                            ft.Button(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(
                                            ft.Icons.DOWNLOAD,
                                            color=ft.Colors.WHITE,
                                        ),
                                        ft.Text(
                                            "CSV İndir",
                                            color=ft.Colors.WHITE,
                                        ),
                                    ],
                                    tight=True,
                                ),
                                bgcolor=ft.Colors.GREEN_700,
                                on_click=export_report_csv,
                            ),
                        ],
                        wrap=True,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                wrap=True,
            ),
            ft.ResponsiveRow(
                controls=[
                    create_stat_card(
                        "Müşteriler",
                        str(len(customers)),
                        ft.Icons.GROUP,
                        ft.Colors.BLUE_700,
                    ),
                    create_stat_card(
                        "Dükkanlar",
                        str(len(properties)),
                        ft.Icons.STORE,
                        ft.Colors.GREEN_700,
                    ),
                    create_stat_card(
                        "Randevular",
                        str(len(appointments)),
                        ft.Icons.CALENDAR_MONTH,
                        ft.Colors.ORANGE_700,
                    ),
                    create_stat_card(
                        "Dokümanlar",
                        str(len(documents)),
                        ft.Icons.DESCRIPTION,
                        ft.Colors.PURPLE_700,
                    ),
                ],
                spacing=10,
                run_spacing=10,
            ),
            ft.ResponsiveRow(
                controls=[
                    create_distribution_box(
                        "Müşteri Durumları",
                        [
                            (
                                "Aktif",
                                active_customers,
                                ft.Colors.GREEN_700,
                            ),
                            (
                                "Potansiyel",
                                potential_customers,
                                ft.Colors.ORANGE_700,
                            ),
                            (
                                "Pasif",
                                passive_customers,
                                ft.Colors.GREY_600,
                            ),
                            (
                                "Yakın / Favori",
                                favorite_customers,
                                ft.Colors.RED_600,
                            ),
                        ],
                        len(customers),
                    ),
                    create_distribution_box(
                        "Dükkan Durumları",
                        [
                            (
                                "Aktif",
                                active_properties,
                                ft.Colors.GREEN_700,
                            ),
                            (
                                "Pasif",
                                passive_properties,
                                ft.Colors.GREY_600,
                            ),
                            (
                                "Satıldı",
                                sold_properties,
                                ft.Colors.BLUE_700,
                            ),
                            (
                                "Kiralandı",
                                rented_properties,
                                ft.Colors.PURPLE_700,
                            ),
                        ],
                        len(properties),
                    ),
                ],
                spacing=10,
                run_spacing=10,
            ),
            ft.ResponsiveRow(
                controls=[
                    create_distribution_box(
                        "Randevu Durumları",
                        [
                            (
                                "Bekliyor",
                                waiting_appointments,
                                ft.Colors.ORANGE_700,
                            ),
                            (
                                "Onaylandı",
                                approved_appointments,
                                ft.Colors.BLUE_700,
                            ),
                            (
                                "Tamamlandı",
                                completed_appointments,
                                ft.Colors.GREEN_700,
                            ),
                            (
                                "İptal Edildi",
                                cancelled_appointments,
                                ft.Colors.RED_700,
                            ),
                        ],
                        len(appointments),
                    ),
                    create_distribution_box(
                        "İlan Türleri",
                        [
                            (
                                "Satılık",
                                sale_listings,
                                ft.Colors.BLUE_700,
                            ),
                            (
                                "Kiralık",
                                rent_listings,
                                ft.Colors.ORANGE_700,
                            ),
                        ],
                        len(properties),
                    ),
                ],
                spacing=10,
                run_spacing=10,
            ),
            report_box(
                "Performans Özeti",
                [
                    ("Randevu dönüşüm oranı", f"%{conversion_rate}"),
                    ("Toplam çalışan", len(employees)),
                    ("Aktif çalışan", active_employees),
                    ("Pasif çalışan", passive_employees),
                    ("Toplam doküman", len(documents)),
                    (
                        "İlişkili doküman",
                        sum(
                            1
                            for item in documents
                            if item["related_to"]
                        ),
                    ),
                ],
            ),
            report_box(
                "En Yoğun Bölgeler",
                (
                    top_districts
                    if top_districts
                    else [("Henüz bölge verisi yok", 0)]
                ),
            ),
            report_box(
                "Gayrimenkul Türü Dağılımı",
                (
                    top_property_types
                    if top_property_types
                    else [("Henüz gayrimenkul verisi yok", 0)]
                ),
            ),
            report_box(
                "Doküman Türü Dağılımı",
                (
                    sorted(
                        document_type_counts.items(),
                        key=lambda item: (-item[1], item[0].lower()),
                    )
                    if document_type_counts
                    else [("Henüz doküman verisi yok", 0)]
                ),
            ),
        ]

        return report_controls

    # --------------------------------------------------
    # AYLIK FAALİYET RAPORU
    # --------------------------------------------------

    def build_monthly_activity_page():
        month_names = {
            1: "Ocak",
            2: "Şubat",
            3: "Mart",
            4: "Nisan",
            5: "Mayıs",
            6: "Haziran",
            7: "Temmuz",
            8: "Ağustos",
            9: "Eylül",
            10: "Ekim",
            11: "Kasım",
            12: "Aralık",
        }

        def parse_date(value):
            try:
                return datetime.strptime(value, "%d.%m.%Y")
            except (ValueError, TypeError):
                return None

        def is_selected_period(date_value):
            return (
                date_value is not None
                and date_value.month == selected_report_month
                and date_value.year == selected_report_year
            )

        async def period_changed(e):
            nonlocal selected_report_month
            nonlocal selected_report_year

            selected_report_month = int(month_dropdown.value)
            selected_report_year = int(year_dropdown.value)

            content_area.controls.clear()
            content_area.controls.extend(
                build_monthly_activity_page()
            )
            page.update()

        async def export_monthly_csv(e):
            try:
                root = tk.Tk()
                root.withdraw()
                root.attributes("-topmost", True)

                default_name = (
                    "kalem_emlak_aylik_faaliyet_"
                    f"{selected_report_year}_"
                    f"{selected_report_month:02d}.csv"
                )

                selected_path = filedialog.asksaveasfilename(
                    title="Aylık Faaliyet Raporunu Kaydet",
                    defaultextension=".csv",
                    initialfile=default_name,
                    filetypes=[
                        ("CSV Dosyası", "*.csv"),
                        ("Tüm Dosyalar", "*.*"),
                    ],
                )

                root.destroy()

                if not selected_path:
                    return

                rows = [
                    ["KALEM EMLAK AYLIK FAALİYET RAPORU"],
                    [
                        "Dönem",
                        f"{month_names[selected_report_month]} "
                        f"{selected_report_year}",
                    ],
                    [
                        "Oluşturulma Tarihi",
                        datetime.now().strftime("%d.%m.%Y %H:%M"),
                    ],
                    [],
                    ["ÖZET"],
                    ["Toplam randevu", len(monthly_appointments)],
                    ["Tamamlanan randevu", completed],
                    ["Bekleyen randevu", waiting],
                    ["Onaylanan randevu", approved],
                    ["İptal edilen randevu", cancelled],
                    ["Toplam doküman", len(monthly_documents)],
                    ["Yeni müşteri", new_customer_count],
                    ["Yeni dükkan", new_property_count],
                    ["Satılan dükkan", sold_count],
                    ["Kiralanan dükkan", rented_count],
                    ["Dönüşüm oranı", f"%{conversion_rate}"],
                    [],
                    ["RANDEVULAR"],
                    [
                        "Müşteri",
                        "Tarih",
                        "Saat",
                        "Gayrimenkul",
                        "Durum",
                    ],
                ]

                for item in monthly_appointments:
                    rows.append(
                        [
                            item["customer"],
                            item["date"],
                            item["time"],
                            item["property"],
                            item["status"],
                        ]
                    )

                rows.append([])
                rows.append(["DOKÜMANLAR"])
                rows.append(
                    [
                        "Başlık",
                        "Tür",
                        "İlişkili Kayıt",
                        "Tarih",
                    ]
                )

                for item in monthly_documents:
                    rows.append(
                        [
                            item["title"],
                            item["document_type"],
                            item["related_to"],
                            item["document_date"],
                        ]
                    )

                with open(
                    selected_path,
                    "w",
                    newline="",
                    encoding="utf-8-sig",
                ) as csv_file:
                    writer = csv.writer(csv_file, delimiter=";")
                    writer.writerows(rows)

                show_message(
                    "Aylık faaliyet raporu CSV olarak kaydedildi.",
                    ft.Colors.GREEN_700,
                )

            except Exception as error:
                show_message(
                    f"Rapor kaydedilemedi: {error}",
                    ft.Colors.RED_700,
                )

        month_dropdown = ft.Dropdown(
            label="Ay",
            value=str(selected_report_month),
            options=[
                ft.DropdownOption(
                    key=str(month),
                    text=name,
                )
                for month, name in month_names.items()
            ],
            on_select=period_changed,
        )

        year_dropdown = ft.Dropdown(
            label="Yıl",
            value=str(selected_report_year),
            options=[
                ft.DropdownOption(
                    key=str(year),
                    text=str(year),
                )
                for year in range(
                    datetime.now().year - 5,
                    datetime.now().year + 2,
                )
            ],
            on_select=period_changed,
        )

        monthly_appointments = [
            item
            for item in appointments
            if is_selected_period(parse_date(item["date"]))
        ]

        monthly_documents = [
            item
            for item in documents
            if is_selected_period(parse_date(item["document_date"]))
        ]

        waiting = sum(
            1 for item in monthly_appointments
            if item["status"] == "Bekliyor"
        )
        approved = sum(
            1 for item in monthly_appointments
            if item["status"] == "Onaylandı"
        )
        completed = sum(
            1 for item in monthly_appointments
            if item["status"] == "Tamamlandı"
        )
        cancelled = sum(
            1 for item in monthly_appointments
            if item["status"] == "İptal Edildi"
        )

        conversion_rate = (
            round(
                completed / len(monthly_appointments) * 100,
                1,
            )
            if monthly_appointments
            else 0
        )

        # Mevcut şemada müşteri ve dükkan kayıt tarihleri tutulmadığı için,
        # aylık yeni kayıt sayısı güvenli biçimde 0 gösterilir.
        new_customer_count = 0
        new_property_count = 0

        sold_count = sum(
            1 for item in properties
            if item["status"] == "Satıldı"
        )
        rented_count = sum(
            1 for item in properties
            if item["status"] == "Kiralandı"
        )

        activity_cards = ft.ResponsiveRow(
            controls=[
                create_stat_card(
                    "Randevu",
                    str(len(monthly_appointments)),
                    ft.Icons.CALENDAR_MONTH,
                    ft.Colors.BLUE_700,
                ),
                create_stat_card(
                    "Tamamlanan",
                    str(completed),
                    ft.Icons.TASK_ALT,
                    ft.Colors.GREEN_700,
                ),
                create_stat_card(
                    "Doküman",
                    str(len(monthly_documents)),
                    ft.Icons.DESCRIPTION,
                    ft.Colors.PURPLE_700,
                ),
                create_stat_card(
                    "Dönüşüm",
                    f"%{conversion_rate}",
                    ft.Icons.TRENDING_UP,
                    ft.Colors.ORANGE_700,
                ),
            ],
            spacing=10,
            run_spacing=10,
        )

        appointment_distribution = report_box(
            "Randevu Durumları",
            [
                ("Bekleyen", waiting),
                ("Onaylanan", approved),
                ("Tamamlanan", completed),
                ("İptal edilen", cancelled),
            ],
        )

        portfolio_summary = report_box(
            "Portföy Özeti",
            [
                ("Toplam müşteri", len(customers)),
                (
                    "Yakın / favori müşteri",
                    sum(
                        1
                        for item in customers
                        if bool(item.get("favorite", 0))
                    ),
                ),
                ("Toplam dükkan", len(properties)),
                (
                    "Aktif dükkan",
                    sum(
                        1
                        for item in properties
                        if item["status"] == "Aktif"
                    ),
                ),
                ("Satılan dükkan", sold_count),
                ("Kiralanan dükkan", rented_count),
            ],
        )

        controls = [
            ft.Row(
                controls=[
                    ft.Column(
                        controls=[
                            ft.Text(
                                "Aylık Faaliyet Raporu",
                                size=20,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                (
                                    f"{month_names[selected_report_month]} "
                                    f"{selected_report_year}"
                                ),
                                size=13,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        spacing=2,
                    ),
                    ft.Button(
                        content=ft.Row(
                            controls=[
                                ft.Icon(
                                    ft.Icons.DOWNLOAD,
                                    color=ft.Colors.WHITE,
                                ),
                                ft.Text(
                                    "CSV İndir",
                                    color=ft.Colors.WHITE,
                                ),
                            ],
                            tight=True,
                        ),
                        bgcolor=ft.Colors.GREEN_700,
                        on_click=export_monthly_csv,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                wrap=True,
            ),
            ft.Row(
                controls=[
                    month_dropdown,
                    year_dropdown,
                ],
                wrap=True,
            ),
            activity_cards,
            appointment_distribution,
            portfolio_summary,
        ]

        controls.append(
            ft.Text(
                "Ay İçindeki Randevular",
                size=18,
                weight=ft.FontWeight.BOLD,
            )
        )

        if monthly_appointments:
            for item in sorted(
                monthly_appointments,
                key=lambda data: (
                    parse_date(data["date"]),
                    data["time"],
                ),
            ):
                controls.append(
                    ft.Container(
                        content=ft.Row(
                            controls=[
                                ft.Icon(
                                    ft.Icons.EVENT,
                                    color=ft.Colors.BLUE_700,
                                ),
                                ft.Column(
                                    controls=[
                                        ft.Text(
                                            item["customer"],
                                            weight=ft.FontWeight.BOLD,
                                        ),
                                        ft.Text(
                                            (
                                                f"{item['date']} "
                                                f"{item['time']} • "
                                                f"{item['property']}"
                                            ),
                                            size=12,
                                            color=ft.Colors.GREY_600,
                                        ),
                                    ],
                                    spacing=2,
                                    expand=True,
                                ),
                                ft.Container(
                                    content=ft.Text(
                                        item["status"],
                                        size=11,
                                        color=ft.Colors.WHITE,
                                    ),
                                    bgcolor=get_status_color(
                                        item["status"]
                                    ),
                                    border_radius=15,
                                    padding=ft.Padding.symmetric(
                                        horizontal=9,
                                        vertical=4,
                                    ),
                                ),
                            ],
                        ),
                        bgcolor=ft.Colors.WHITE,
                        padding=12,
                        border_radius=10,
                    )
                )
        else:
            controls.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Icon(
                                ft.Icons.EVENT_BUSY,
                                size=58,
                                color=ft.Colors.GREY_400,
                            ),
                            ft.Text(
                                "Bu dönemde randevu bulunmuyor.",
                                weight=ft.FontWeight.BOLD,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=28,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            )

        controls.append(
            ft.Text(
                "Ay İçindeki Dokümanlar",
                size=18,
                weight=ft.FontWeight.BOLD,
            )
        )

        if monthly_documents:
            for item in monthly_documents:
                controls.append(
                    ft.Container(
                        content=ft.Row(
                            controls=[
                                ft.Icon(
                                    ft.Icons.DESCRIPTION,
                                    color=ft.Colors.PURPLE_700,
                                ),
                                ft.Column(
                                    controls=[
                                        ft.Text(
                                            item["title"],
                                            weight=ft.FontWeight.BOLD,
                                        ),
                                        ft.Text(
                                            (
                                                f"{item['document_type']} • "
                                                f"{item['document_date']}"
                                            ),
                                            size=12,
                                            color=ft.Colors.GREY_600,
                                        ),
                                    ],
                                    spacing=2,
                                    expand=True,
                                ),
                                ft.Text(
                                    item["related_to"] or "İlişkisiz",
                                    size=12,
                                ),
                            ],
                        ),
                        bgcolor=ft.Colors.WHITE,
                        padding=12,
                        border_radius=10,
                    )
                )
        else:
            controls.append(
                ft.Container(
                    content=ft.Text(
                        "Bu dönemde doküman kaydı bulunmuyor.",
                        weight=ft.FontWeight.BOLD,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=24,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            )

        return controls

    # --------------------------------------------------
    # BRANDALAR
    # --------------------------------------------------

    def banner_status_color(status: str):
        colors = {
            "Asılı": ft.Colors.GREEN_700,
            "Hazırlanıyor": ft.Colors.ORANGE_700,
            "Kaldırıldı": ft.Colors.GREY_600,
            "Hasarlı": ft.Colors.RED_700,
        }
        return colors.get(status, ft.Colors.BLUE_GREY_700)

    def refresh_banners_page():
        if selected_page != "Brandalar":
            return

        content_area.controls.clear()
        content_area.controls.extend(build_banners_page())
        page.update()

    def open_banner_form(banner=None):
        property_input = ft.TextField(
            label="Dükkan / İlan Adı",
            prefix_icon=ft.Icons.STORE,
            value=banner["property_name"] if banner else "",
        )

        type_input = ft.Dropdown(
            label="Branda Türü",
            value=banner["banner_type"] if banner else "Satılık",
            options=[
                ft.DropdownOption(key="Satılık", text="Satılık"),
                ft.DropdownOption(key="Kiralık", text="Kiralık"),
                ft.DropdownOption(key="Yeni Proje", text="Yeni Proje"),
                ft.DropdownOption(key="Kurumsal", text="Kurumsal"),
                ft.DropdownOption(key="Diğer", text="Diğer"),
            ],
        )

        install_date_input = ft.TextField(
            label="Asılma Tarihi",
            hint_text="10.07.2026",
            prefix_icon=ft.Icons.CALENDAR_MONTH,
            value=banner["install_date"] if banner else "",
        )

        remove_date_input = ft.TextField(
            label="Kaldırılma Tarihi",
            hint_text="Boş bırakılabilir",
            prefix_icon=ft.Icons.EVENT_BUSY,
            value=banner["remove_date"] if banner else "",
        )

        employee_input = ft.TextField(
            label="Sorumlu Çalışan",
            prefix_icon=ft.Icons.PERSON,
            value=banner["responsible_employee"] if banner else "",
        )

        status_input = ft.Dropdown(
            label="Durum",
            value=banner["status"] if banner else "Asılı",
            options=[
                ft.DropdownOption(key="Asılı", text="Asılı"),
                ft.DropdownOption(key="Hazırlanıyor", text="Hazırlanıyor"),
                ft.DropdownOption(key="Kaldırıldı", text="Kaldırıldı"),
                ft.DropdownOption(key="Hasarlı", text="Hasarlı"),
            ],
        )

        location_input = ft.TextField(
            label="Branda Konumu",
            hint_text="Örnek: Ön cephe, sağ vitrin",
            prefix_icon=ft.Icons.LOCATION_ON,
            value=banner["location_note"] if banner else "",
        )

        photo_input = ft.TextField(
            label="Fotoğraf Yolu",
            prefix_icon=ft.Icons.IMAGE,
            value=banner["photo_path"] if banner else "",
            read_only=True,
        )

        selected_photo = {"path": None}

        async def choose_photo(e):
            try:
                root = tk.Tk()
                root.withdraw()
                root.attributes("-topmost", True)

                selected_path = filedialog.askopenfilename(
                    title="Branda Fotoğrafı Seç",
                    filetypes=[
                        ("Görseller", "*.jpg *.jpeg *.png *.webp"),
                        ("Tüm Dosyalar", "*.*"),
                    ],
                )

                root.destroy()

                if not selected_path:
                    return

                selected_photo["path"] = selected_path
                photo_input.value = Path(selected_path).name
                page.update()

            except Exception as error:
                show_message(
                    f"Fotoğraf seçilemedi: {error}",
                    ft.Colors.RED_700,
                )

        choose_photo_button = ft.Button(
            content=ft.Row(
                controls=[
                    ft.Icon(ft.Icons.UPLOAD_FILE),
                    ft.Text("Fotoğraf Seç"),
                ],
                tight=True,
            ),
            on_click=choose_photo,
        )

        note_input = ft.TextField(
            label="Not",
            prefix_icon=ft.Icons.NOTES,
            value=banner["note"] if banner else "",
            multiline=True,
            min_lines=2,
            max_lines=4,
        )

        async def close_form(e):
            page.pop_dialog()

        async def save_banner(e):
            nonlocal banners

            property_name = (property_input.value or "").strip()
            install_date = (install_date_input.value or "").strip()
            remove_date = (remove_date_input.value or "").strip()

            if not property_name:
                show_message(
                    "Dükkan veya ilan adı zorunludur.",
                    ft.Colors.RED_700,
                )
                return

            for value, label in [
                (install_date, "Asılma tarihi"),
                (remove_date, "Kaldırılma tarihi"),
            ]:
                if value:
                    try:
                        datetime.strptime(value, "%d.%m.%Y")
                    except ValueError:
                        show_message(
                            f"{label} 10.07.2026 biçiminde olmalıdır.",
                            ft.Colors.RED_700,
                        )
                        return

            photo_path = (photo_input.value or "").strip()

            if selected_photo["path"]:
                try:
                    banner_dir = BASE_DIR / "branda_fotograflari"
                    banner_dir.mkdir(exist_ok=True)

                    source_file = Path(selected_photo["path"])
                    destination = banner_dir / source_file.name

                    counter = 1
                    while destination.exists():
                        destination = (
                            banner_dir
                            / f"{source_file.stem}_{counter}{source_file.suffix}"
                        )
                        counter += 1

                    shutil.copy2(source_file, destination)
                    photo_path = str(destination)

                except Exception as error:
                    show_message(
                        f"Fotoğraf kopyalanamadı: {error}",
                        ft.Colors.RED_700,
                    )
                    return

            elif banner and banner["photo_path"]:
                photo_path = banner["photo_path"]

            data = {
                "property_name": property_name,
                "banner_type": type_input.value or "Satılık",
                "install_date": install_date,
                "remove_date": remove_date,
                "responsible_employee": (
                    employee_input.value or ""
                ).strip(),
                "status": status_input.value or "Asılı",
                "location_note": (
                    location_input.value or ""
                ).strip(),
                "photo_path": photo_path,
                "note": (note_input.value or "").strip(),
            }

            try:
                if banner:
                    update_banner(banner["id"], data)
                    message = "Branda güncellendi."
                else:
                    insert_banner(data)
                    message = "Yeni branda eklendi."

                banners = load_banners()

            except sqlite3.Error as error:
                show_message(
                    f"Veritabanı hatası: {error}",
                    ft.Colors.RED_700,
                )
                return

            page.pop_dialog()
            refresh_banners_page()
            show_message(message, ft.Colors.GREEN_700)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(
                "Brandayı Düzenle" if banner else "Yeni Branda"
            ),
            content=ft.Container(
                content=ft.Column(
                    controls=[
                        property_input,
                        type_input,
                        install_date_input,
                        remove_date_input,
                        employee_input,
                        status_input,
                        location_input,
                        photo_input,
                        choose_photo_button,
                        note_input,
                    ],
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=12,
                ),
                width=500,
                height=620,
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("İptal"),
                    on_click=close_form,
                ),
                ft.Button(
                    content=ft.Text(
                        "Kaydet",
                        color=ft.Colors.WHITE,
                    ),
                    bgcolor=ft.Colors.BLUE_700,
                    on_click=save_banner,
                ),
            ],
        )

        page.show_dialog(dialog)

    def confirm_delete_banner(banner):
        async def cancel_delete(e):
            page.pop_dialog()

        async def delete_banner(e):
            nonlocal banners

            try:
                photo_path = (banner["photo_path"] or "").strip()
                delete_banner_from_database(banner["id"])

                if photo_path:
                    path = Path(photo_path)
                    banner_dir = BASE_DIR / "branda_fotograflari"

                    if path.exists() and banner_dir in path.parents:
                        path.unlink()

                banners = load_banners()

            except Exception as error:
                page.pop_dialog()
                show_message(
                    f"Branda silinemedi: {error}",
                    ft.Colors.RED_700,
                )
                return

            page.pop_dialog()
            refresh_banners_page()
            show_message("Branda silindi.", ft.Colors.RED_700)

        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("Brandayı Sil"),
                content=ft.Text(
                    f"{banner['property_name']} kaydı silinsin mi?"
                ),
                actions=[
                    ft.TextButton(
                        content=ft.Text("Vazgeç"),
                        on_click=cancel_delete,
                    ),
                    ft.Button(
                        content=ft.Text(
                            "Sil",
                            color=ft.Colors.WHITE,
                        ),
                        bgcolor=ft.Colors.RED_700,
                        on_click=delete_banner,
                    ),
                ],
            )
        )

    def create_banner_card(banner):
        async def edit_click(e):
            open_banner_form(banner)

        async def delete_click(e):
            confirm_delete_banner(banner)

        async def open_photo_click(e):
            path_value = (banner["photo_path"] or "").strip()

            if not path_value:
                show_message(
                    "Bu brandaya ait fotoğraf bulunmuyor.",
                    ft.Colors.ORANGE_700,
                )
                return

            path = Path(path_value)

            if not path.exists():
                show_message(
                    "Fotoğraf dosyası bulunamadı.",
                    ft.Colors.RED_700,
                )
                return

            try:
                os.startfile(str(path))
            except Exception as error:
                show_message(
                    f"Fotoğraf açılamadı: {error}",
                    ft.Colors.RED_700,
                )

        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.Container(
                                content=ft.Icon(
                                    ft.Icons.FLAG,
                                    color=ft.Colors.WHITE,
                                ),
                                width=48,
                                height=48,
                                bgcolor=banner_status_color(
                                    banner["status"]
                                ),
                                border_radius=12,
                                alignment=ft.Alignment.CENTER,
                            ),
                            ft.Column(
                                controls=[
                                    ft.Text(
                                        banner["property_name"],
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        banner["banner_type"],
                                        size=12,
                                        color=ft.Colors.GREY_600,
                                    ),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            ft.Container(
                                content=ft.Text(
                                    banner["status"],
                                    size=11,
                                    color=ft.Colors.WHITE,
                                ),
                                bgcolor=banner_status_color(
                                    banner["status"]
                                ),
                                border_radius=15,
                                padding=ft.Padding.symmetric(
                                    horizontal=9,
                                    vertical=4,
                                ),
                            ),
                        ],
                    ),
                    ft.Divider(),
                    ft.Text(
                        f"Asılma tarihi: "
                        f"{banner['install_date'] or 'Belirtilmedi'}"
                    ),
                    ft.Text(
                        f"Kaldırılma tarihi: "
                        f"{banner['remove_date'] or 'Belirtilmedi'}"
                    ),
                    ft.Text(
                        f"Sorumlu: "
                        f"{banner['responsible_employee'] or 'Belirtilmedi'}"
                    ),
                    ft.Text(
                        f"Konum: "
                        f"{banner['location_note'] or 'Belirtilmedi'}"
                    ),
                    ft.Text(
                        banner["note"] or "Not eklenmedi",
                        size=12,
                        color=ft.Colors.GREY_600,
                    ),
                    ft.Row(
                        controls=[
                            ft.TextButton(
                                content=ft.Text("Fotoğrafı Aç"),
                                on_click=open_photo_click,
                            ),
                            ft.TextButton(
                                content=ft.Text("Düzenle"),
                                on_click=edit_click,
                            ),
                            ft.TextButton(
                                content=ft.Text("Sil"),
                                on_click=delete_click,
                                style=ft.ButtonStyle(
                                    color=ft.Colors.RED_700,
                                ),
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.END,
                        wrap=True,
                    ),
                ],
                spacing=8,
            ),
            bgcolor=ft.Colors.WHITE,
            padding=15,
            border_radius=12,
        )

    def build_banners_page():
        async def add_click(e):
            open_banner_form()

        async def search_changed(e):
            nonlocal banner_search_query
            banner_search_query = (
                e.control.value or ""
            ).strip().lower()
            refresh_banners_page()

        filtered = banners

        if banner_search_query:
            filtered = [
                item
                for item in banners
                if banner_search_query
                in item["property_name"].lower()
                or banner_search_query
                in item["banner_type"].lower()
                or banner_search_query
                in item["responsible_employee"].lower()
                or banner_search_query
                in item["status"].lower()
            ]

        hanging_count = sum(
            1 for item in banners
            if item["status"] == "Asılı"
        )
        preparing_count = sum(
            1 for item in banners
            if item["status"] == "Hazırlanıyor"
        )
        removed_count = sum(
            1 for item in banners
            if item["status"] == "Kaldırıldı"
        )

        controls = [
            ft.Row(
                controls=[
                    ft.Column(
                        controls=[
                            ft.Text(
                                "Branda Yönetimi",
                                size=20,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                f"Toplam {len(banners)} branda kaydı",
                                size=13,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        spacing=2,
                    ),
                    ft.Button(
                        content=ft.Row(
                            controls=[
                                ft.Icon(
                                    ft.Icons.ADD,
                                    color=ft.Colors.WHITE,
                                ),
                                ft.Text(
                                    "Yeni Branda",
                                    color=ft.Colors.WHITE,
                                ),
                            ],
                            tight=True,
                        ),
                        bgcolor=ft.Colors.BLUE_700,
                        on_click=add_click,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                wrap=True,
            ),
            ft.ResponsiveRow(
                controls=[
                    create_stat_card(
                        "Asılı",
                        str(hanging_count),
                        ft.Icons.FLAG,
                        ft.Colors.GREEN_700,
                    ),
                    create_stat_card(
                        "Hazırlanıyor",
                        str(preparing_count),
                        ft.Icons.SCHEDULE,
                        ft.Colors.ORANGE_700,
                    ),
                    create_stat_card(
                        "Kaldırıldı",
                        str(removed_count),
                        ft.Icons.FLAG_OUTLINED,
                        ft.Colors.GREY_600,
                    ),
                ],
                spacing=10,
                run_spacing=10,
            ),
            ft.TextField(
                label="Branda ara",
                hint_text="Dükkan, tür, çalışan veya durum",
                prefix_icon=ft.Icons.SEARCH,
                value=banner_search_query,
                on_change=search_changed,
            ),
        ]

        if filtered:
            controls.extend(
                create_banner_card(item)
                for item in filtered
            )
        else:
            controls.append(
                ft.Container(
                    content=ft.Text(
                        "Branda kaydı bulunamadı.",
                        size=18,
                        weight=ft.FontWeight.BOLD,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=35,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            )

        return controls

    # --------------------------------------------------
    # PROFİL
    # --------------------------------------------------

    def build_profile_page():
        name_input = ft.TextField(
            label="Ad Soyad",
            prefix_icon=ft.Icons.PERSON,
            value=profile_data["name"],
        )

        title_input = ft.TextField(
            label="Görev",
            prefix_icon=ft.Icons.BADGE,
            value=profile_data["title"],
        )

        phone_input = ft.TextField(
            label="Telefon",
            prefix_icon=ft.Icons.PHONE,
            value=profile_data["phone"],
            keyboard_type=ft.KeyboardType.PHONE,
        )

        email_input = ft.TextField(
            label="E-posta",
            prefix_icon=ft.Icons.EMAIL,
            value=profile_data["email"],
            keyboard_type=ft.KeyboardType.EMAIL,
        )

        username_input = ft.TextField(
            label="Kullanıcı Adı",
            prefix_icon=ft.Icons.ACCOUNT_CIRCLE,
            value=profile_data["username"],
        )

        password_input = ft.TextField(
            label="Yeni Şifre",
            prefix_icon=ft.Icons.LOCK,
            password=True,
            can_reveal_password=True,
            hint_text="Değiştirmek istemiyorsanız boş bırakın",
        )

        photo_name = (
            Path(profile_data["photo_path"]).name
            if profile_data["photo_path"]
            else "Profil fotoğrafı seçilmedi"
        )

        photo_text = ft.Text(
            photo_name,
            size=12,
            color=ft.Colors.GREY_600,
        )

        async def choose_profile_photo(e):
            try:
                root = tk.Tk()
                root.withdraw()
                root.attributes("-topmost", True)

                selected_path = filedialog.askopenfilename(
                    title="Profil Fotoğrafı Seç",
                    filetypes=[
                        ("Görseller", "*.jpg *.jpeg *.png *.webp"),
                        ("Tüm Dosyalar", "*.*"),
                    ],
                )

                root.destroy()

                if not selected_path:
                    return

                profile_dir = BASE_DIR / "profil_fotograflari"
                profile_dir.mkdir(exist_ok=True)

                source_file = Path(selected_path)
                destination = profile_dir / source_file.name

                counter = 1
                while destination.exists():
                    destination = (
                        profile_dir
                        / f"{source_file.stem}_{counter}{source_file.suffix}"
                    )
                    counter += 1

                shutil.copy2(source_file, destination)

                profile_data["photo_path"] = str(destination)
                photo_text.value = destination.name

                page.update()

                show_message(
                    "Profil fotoğrafı seçildi.",
                    ft.Colors.GREEN_700,
                )

            except Exception as error:
                show_message(
                    f"Fotoğraf seçilemedi: {error}",
                    ft.Colors.RED_700,
                )

        async def save_profile(e):
            name = (name_input.value or "").strip()
            username = (username_input.value or "").strip()

            if not name:
                show_message(
                    "Ad soyad alanı zorunludur.",
                    ft.Colors.RED_700,
                )
                return

            if not username:
                show_message(
                    "Kullanıcı adı zorunludur.",
                    ft.Colors.RED_700,
                )
                return

            profile_data["name"] = name
            profile_data["title"] = (title_input.value or "").strip()
            profile_data["phone"] = (phone_input.value or "").strip()
            profile_data["email"] = (email_input.value or "").strip()
            profile_data["username"] = username

            if not isinstance(page.data, dict):
                page.data = {}

            page.data.update(
                {
                    "user_name": profile_data["name"],
                    "user_role_name": profile_data["title"],
                    "user_phone": profile_data["phone"],
                    "user_email": profile_data["email"],
                    "user_username": profile_data["username"],
                }
            )

            initials = "".join(
                part[0].upper()
                for part in name.split()
                if part
            )[:2]

            profile_avatar.content = ft.Text(
                initials or "YK",
                color=ft.Colors.WHITE,
                weight=ft.FontWeight.BOLD,
            )

            page.update()

            show_message(
                "Profil bilgileri güncellendi.",
                ft.Colors.GREEN_700,
            )

        async def logout_click(e):
            page.clean()
            page.title = "Giriş Ekranı"

            page.add(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Icon(
                                ft.Icons.LOGOUT,
                                size=65,
                                color=ft.Colors.BLUE_GREY_400,
                            ),
                            ft.Text(
                                "Oturum kapatıldı.",
                                size=22,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                "Uygulamayı yeniden başlatarak tekrar giriş yapabilirsiniz.",
                                color=ft.Colors.GREY_600,
                                text_align=ft.TextAlign.CENTER,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        alignment=ft.MainAxisAlignment.CENTER,
                    ),
                    expand=True,
                    alignment=ft.Alignment.CENTER,
                )
            )

            page.update()

        profile_image_control = (
            ft.Image(
                src=profile_data["photo_path"],
                width=110,
                height=110,
                fit="cover",
                border_radius=55,
            )
            if profile_data["photo_path"]
            else ft.CircleAvatar(
                content=ft.Icon(
                    ft.Icons.PERSON,
                    size=52,
                    color=ft.Colors.WHITE,
                ),
                bgcolor=ft.Colors.BLUE_700,
                radius=55,
            )
        )

        return [
            ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Image(
                            src="kalem_logo_v2.png",
                            width=105,
                            height=68,
                            fit="contain",
                        ),
                        ft.Column(
                            controls=[
                                ft.Text(
                                    "Kalem Emlak",
                                    size=20,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                ft.Text(
                                    "Kullanıcı Profili",
                                    size=13,
                                    color=ft.Colors.GREY_600,
                                ),
                            ],
                            spacing=2,
                        ),
                    ],
                ),
                bgcolor=ft.Colors.WHITE,
                padding=14,
                border_radius=12,
            ),
            ft.Row(
                controls=[
                    ft.Text(
                        "Profil",
                        size=22,
                        weight=ft.FontWeight.BOLD,
                    ),
                ],
            ),
            ft.Container(
                content=ft.Column(
                    controls=[
                        profile_image_control,
                        photo_text,
                        ft.Button(
                            content=ft.Row(
                                controls=[
                                    ft.Icon(ft.Icons.UPLOAD_FILE),
                                    ft.Text("Profil Fotoğrafı Seç"),
                                ],
                                tight=True,
                            ),
                            on_click=choose_profile_photo,
                        ),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=10,
                ),
                bgcolor=ft.Colors.WHITE,
                padding=20,
                border_radius=14,
            ),
            ft.Container(
                content=ft.Column(
                    controls=[
                        name_input,
                        title_input,
                        phone_input,
                        email_input,
                        username_input,
                        password_input,
                        ft.Row(
                            controls=[
                                ft.Button(
                                    content=ft.Row(
                                        controls=[
                                            ft.Icon(
                                                ft.Icons.SAVE,
                                                color=ft.Colors.WHITE,
                                            ),
                                            ft.Text(
                                                "Profili Kaydet",
                                                color=ft.Colors.WHITE,
                                            ),
                                        ],
                                        tight=True,
                                    ),
                                    bgcolor=ft.Colors.BLUE_700,
                                    on_click=save_profile,
                                ),
                                ft.Button(
                                    content=ft.Row(
                                        controls=[
                                            ft.Icon(
                                                ft.Icons.LOGOUT,
                                                color=ft.Colors.WHITE,
                                            ),
                                            ft.Text(
                                                "Çıkış Yap",
                                                color=ft.Colors.WHITE,
                                            ),
                                        ],
                                        tight=True,
                                    ),
                                    bgcolor=ft.Colors.RED_700,
                                    on_click=logout_click,
                                ),
                            ],
                            alignment=ft.MainAxisAlignment.END,
                            wrap=True,
                        ),
                    ],
                    spacing=12,
                ),
                bgcolor=ft.Colors.WHITE,
                padding=20,
                border_radius=14,
            ),
        ]


    def build_security_center_page():
        logs = load_audit_logs(300)
        customer_views = load_customer_view_summary(30)

        failed_logins = sum(
            1
            for item in logs
            if item.get("action") == "Başarısız giriş denemesi"
        )

        total_customer_views = sum(
            int(item.get("view_count") or 0)
            for item in customer_views
        )

        async def show_view_details(summary_item):
            details = load_customer_view_details(
                int(summary_item["user_id"]),
                int(summary_item["customer_id"]),
                summary_item["view_date"],
            )

            detail_controls = [
                ft.Text(
                    (
                        f"{summary_item['user_name']} • "
                        f"{summary_item['customer_name']} • "
                        f"{summary_item['view_date']}"
                    ),
                    weight=ft.FontWeight.BOLD,
                ),
                ft.Divider(),
            ]

            for detail in details:
                detail_controls.append(
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.ACCESS_TIME,
                                size=18,
                                color=ft.Colors.BLUE_700,
                            ),
                            ft.Text(
                                detail["viewed_at"],
                                expand=True,
                            ),
                        ],
                    )
                )

            page.show_dialog(
                ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Müşteri Görüntüleme Saatleri"),
                    content=ft.Container(
                        content=ft.Column(
                            controls=detail_controls,
                            tight=True,
                            spacing=8,
                            scroll=ft.ScrollMode.AUTO,
                        ),
                        width=500,
                        height=400,
                    ),
                    actions=[
                        ft.Button(
                            content=ft.Text("Kapat"),
                            on_click=lambda e: page.pop_dialog(),
                        ),
                    ],
                )
            )

        view_controls = []

        for summary_item in customer_views:
            async def details_click(
                e,
                selected_item=summary_item,
            ):
                await show_view_details(selected_item)

            view_controls.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Row(
                                controls=[
                                    ft.Icon(
                                        ft.Icons.PERSON_SEARCH,
                                        color=ft.Colors.PURPLE_700,
                                    ),
                                    ft.Column(
                                        controls=[
                                            ft.Text(
                                                summary_item["user_name"],
                                                weight=ft.FontWeight.BOLD,
                                            ),
                                            ft.Text(
                                                summary_item["customer_name"],
                                                size=12,
                                                color=ft.Colors.GREY_600,
                                            ),
                                        ],
                                        expand=True,
                                        spacing=2,
                                    ),
                                    ft.Container(
                                        content=ft.Text(
                                            (
                                                f"{summary_item['view_count']} "
                                                "kez"
                                            ),
                                            color=ft.Colors.WHITE,
                                            weight=ft.FontWeight.BOLD,
                                        ),
                                        bgcolor=ft.Colors.PURPLE_700,
                                        border_radius=14,
                                        padding=ft.Padding.symmetric(
                                            horizontal=10,
                                            vertical=5,
                                        ),
                                    ),
                                ],
                            ),
                            ft.Text(
                                f"Tarih: {summary_item['view_date']}",
                                size=12,
                            ),
                            ft.Text(
                                (
                                    "Saatler: "
                                    f"{summary_item.get('view_times') or '-'}"
                                ),
                                size=12,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.TextButton(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(
                                            ft.Icons.HISTORY,
                                            size=17,
                                        ),
                                        ft.Text("Ayrıntılı Saatleri Aç"),
                                    ],
                                    tight=True,
                                ),
                                on_click=details_click,
                            ),
                        ],
                        spacing=7,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    border=ft.Border.all(
                        1,
                        ft.Colors.PURPLE_100,
                    ),
                    border_radius=10,
                    padding=12,
                )
            )

        if not view_controls:
            view_controls.append(
                ft.Container(
                    content=ft.Text(
                        (
                            "Son 30 günde çalışanlar tarafından "
                            "görüntülenen müşteri bulunmuyor."
                        ),
                        color=ft.Colors.GREY_600,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=20,
                    border_radius=10,
                )
            )

        log_controls = []

        for item in logs:
            entity_text = item.get("entity_type") or "Sistem"
            if item.get("entity_id") is not None:
                entity_text += f" #{item['entity_id']}"

            log_controls.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Row(
                                controls=[
                                    ft.Icon(
                                        ft.Icons.SECURITY,
                                        size=19,
                                        color=ft.Colors.BLUE_GREY_700,
                                    ),
                                    ft.Text(
                                        item.get("action", ""),
                                        weight=ft.FontWeight.BOLD,
                                        expand=True,
                                    ),
                                    ft.Text(
                                        item.get("created_at", ""),
                                        size=11,
                                        color=ft.Colors.GREY_600,
                                    ),
                                ],
                            ),
                            ft.Text(
                                f"{item.get('user_name') or 'Bilinmeyen'} "
                                f"({item.get('user_role') or '-'}) • {entity_text}",
                                size=12,
                                color=ft.Colors.BLUE_GREY_700,
                            ),
                            ft.Text(
                                item.get("details") or "Detay bulunmuyor.",
                                size=12,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        spacing=5,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    border=ft.Border.all(
                        1,
                        ft.Colors.GREY_300,
                    ),
                    border_radius=10,
                    padding=12,
                )
            )

        if not log_controls:
            log_controls.append(
                ft.Container(
                    content=ft.Text(
                        "Henüz güvenlik kaydı bulunmuyor.",
                        color=ft.Colors.GREY_600,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    border_radius=10,
                    padding=20,
                )
            )

        return [
            ft.ResponsiveRow(
                controls=[
                    create_stat_card(
                        "Son 300 işlem",
                        str(len(logs)),
                        ft.Icons.HISTORY,
                        ft.Colors.BLUE_700,
                    ),
                    create_stat_card(
                        "Müşteri görüntüleme",
                        str(total_customer_views),
                        ft.Icons.VISIBILITY,
                        ft.Colors.PURPLE_700,
                    ),
                    create_stat_card(
                        "Başarısız giriş",
                        str(failed_logins),
                        ft.Icons.WARNING_AMBER,
                        ft.Colors.RED_700,
                    ),
                    create_stat_card(
                        "Hesap kilidi",
                        "5 / 30 dk",
                        ft.Icons.LOCK,
                        ft.Colors.ORANGE_700,
                    ),
                ],
                spacing=12,
                run_spacing=12,
            ),
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Text(
                            "Müşteri Görüntüleme Takibi",
                            size=20,
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(
                            (
                                "Son 30 günde hangi çalışanın hangi müşteriyi "
                                "kaç kez ve hangi saatlerde açtığını gösterir."
                            ),
                            color=ft.Colors.GREY_600,
                        ),
                    ],
                    spacing=3,
                ),
                bgcolor=ft.Colors.WHITE,
                border_radius=12,
                padding=16,
            ),
            ft.Column(
                controls=view_controls,
                spacing=8,
            ),
            ft.Divider(height=25),
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Text(
                            "Tüm Güvenlik İşlemleri",
                            size=20,
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(
                            (
                                "Girişler ile müşteri ve dükkan işlemleri "
                                "tarih sırasına göre listelenir."
                            ),
                            color=ft.Colors.GREY_600,
                        ),
                    ],
                    spacing=3,
                ),
                bgcolor=ft.Colors.WHITE,
                border_radius=12,
                padding=16,
            ),
            ft.Column(
                controls=log_controls,
                spacing=8,
            ),
        ]


    # --------------------------------------------------
    # SAYFA DEĞİŞTİRME
    # --------------------------------------------------

    page_information = {
    }

    async def change_page(page_name: str):
        nonlocal selected_page

        selected_page = page_name
        page_title.value = page_name

        content_area.controls.clear()

        if page_name == "Randevular":
            content_area.controls.extend(
                build_appointments_page()
            )
        elif page_name == "Çalışanlar":
            content_area.controls.extend(
                build_employees_page()
            )
        elif page_name == "Müşteriler":
            content_area.controls.extend(
                build_customers_page()
            )
        elif page_name == "Yakın Müşteriler":
            content_area.controls.extend(
                build_nearby_customers_page()
            )
        elif page_name == "Dükkanlar":
            content_area.controls.extend(
                build_properties_page()
            )
        elif page_name == "Dükkan Haritası":
            content_area.controls.extend(
                build_property_map_page()
            )
        elif page_name == "Dokümanlar":
            content_area.controls.extend(
                build_documents_page()
            )
        elif page_name == "Raporlar":
            content_area.controls.extend(
                build_reports_page()
            )
        elif page_name == "Aylık Faaliyet Raporu":
            content_area.controls.extend(
                build_monthly_activity_page()
            )
        elif page_name == "Brandalar":
            content_area.controls.extend(
                build_banners_page()
            )
        elif page_name == "Profil":
            content_area.controls.extend(
                build_profile_page()
            )
        elif page_name == "Güvenlik Merkezi":
            content_area.controls.extend(
                build_security_center_page()
            )
        else:
            title, description, icon = page_information[page_name]

            content_area.controls.append(
                create_empty_page(
                    title,
                    description,
                    icon,
                )
            )

        # Açık olan sol menüyü kapat.
        sidebar_overlay.visible = False
        page.update()

    # --------------------------------------------------
    # MENÜ
    # --------------------------------------------------

    def create_menu_item(title: str, icon):
        async def menu_click(e):
            await change_page(title)

        return ft.Container(
            content=ft.ListTile(
                leading=ft.Icon(
                    icon,
                    color=ft.Colors.BLUE_GREY_700,
                ),
                title=ft.Text(
                    title,
                    size=16,
                    weight=ft.FontWeight.W_500,
                ),
                on_click=menu_click,
            ),
            border_radius=8,
            margin=ft.Margin.symmetric(
                horizontal=8,
                vertical=2,
            ),
            ink=True,
        )

    async def open_drawer(e):
        sidebar_overlay.visible = True
        page.update()

    async def close_drawer(e):
        sidebar_overlay.visible = False
        page.update()

    menu_controls = [
        ft.Container(
            content=ft.Row(
                controls=[
                    ft.Container(
                        content=ft.Image(
                            src="kalem_logo_v2.png",
                            width=95,
                            height=62,
                            fit="contain",
                        ),
                        width=105,
                        height=68,
                        alignment=ft.Alignment.CENTER,
                    ),
                    ft.Column(
                        controls=[
                            ft.Text(
                                "Yönetici Paneli",
                                size=16,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.BLUE_GREY_900,
                            ),
                            ft.Text(
                                "Kalem Emlak",
                                size=12,
                                color=ft.Colors.GREY_600,
                            ),
                        ],
                        spacing=2,
                        expand=True,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.CLOSE,
                        tooltip="Menüyü kapat",
                        on_click=close_drawer,
                    ),
                ],
            ),
            padding=20,
        ),
        ft.Divider(height=1),
        create_menu_item("Randevular", ft.Icons.CALENDAR_MONTH),
        create_menu_item("Çalışanlar", ft.Icons.GROUP),
        create_menu_item("Müşteriler", ft.Icons.PERSON),
        create_menu_item("Yakın Müşteriler", ft.Icons.MY_LOCATION),
        create_menu_item("Dükkanlar", ft.Icons.STORE),
        create_menu_item("Dükkan Haritası", ft.Icons.MAP),
        create_menu_item("Dokümanlar", ft.Icons.DESCRIPTION),
        create_menu_item("Raporlar", ft.Icons.BAR_CHART),
        create_menu_item("Aylık Faaliyet Raporu", ft.Icons.ASSESSMENT),
        create_menu_item("Brandalar", ft.Icons.FLAG),
        create_menu_item("Güvenlik Merkezi", ft.Icons.SECURITY),
        ft.Divider(height=1),
        create_menu_item("Profil", ft.Icons.ACCOUNT_CIRCLE),
    ]

    sidebar_panel = ft.Container(
        content=ft.Column(
            controls=menu_controls,
            spacing=0,
            scroll=ft.ScrollMode.AUTO,
        ),
        width=380,
        bgcolor=ft.Colors.WHITE,
        shadow=ft.BoxShadow(
            blur_radius=18,
            color=ft.Colors.with_opacity(0.18, ft.Colors.BLACK),
            offset=ft.Offset(4, 0),
        ),
    )

    sidebar_backdrop = ft.GestureDetector(
        content=ft.Container(
            expand=True,
            bgcolor=ft.Colors.with_opacity(0.35, ft.Colors.BLACK),
        ),
        on_tap=close_drawer,
        expand=True,
    )

    sidebar_overlay = ft.Row(
        controls=[
            sidebar_panel,
            sidebar_backdrop,
        ],
        spacing=0,
        expand=True,
        visible=False,
    )

    # --------------------------------------------------
    # ÜST BAR
    # --------------------------------------------------

    profile_initials = "".join(
        part[0].upper()
        for part in profile_data["name"].split()
        if part
    )[:2]

    profile_avatar = ft.CircleAvatar(
        content=ft.Text(
            profile_initials or "YK",
            color=ft.Colors.WHITE,
            weight=ft.FontWeight.BOLD,
        ),
        bgcolor=ft.Colors.BLUE_700,
    )

    async def open_profile_from_header(e):
        await change_page("Profil")

    header = ft.Container(
        content=ft.Row(
            controls=[
                ft.IconButton(
                    icon=ft.Icons.MENU,
                    icon_size=28,
                    tooltip="Menüyü aç",
                    on_click=open_drawer,
                ),
                ft.Image(
                    src="kalem_logo_v2.png",
                    width=58,
                    height=38,
                    fit="contain",
                ),
                page_title,
                ft.Container(expand=True),
                ft.IconButton(
                    icon=ft.Icons.NOTIFICATIONS_NONE,
                ),
                ft.GestureDetector(
                    content=profile_avatar,
                    on_tap=open_profile_from_header,
                ),
            ],
        ),
        bgcolor=ft.Colors.WHITE,
        padding=ft.Padding.symmetric(
            horizontal=10,
            vertical=8,
        ),
    )

    # İlk içerik
    content_area.controls.extend(
        build_appointments_page()
    )

    main_layout = ft.Column(
        controls=[
            header,
            ft.Container(
                content=content_area,
                padding=15,
                expand=True,
            ),
        ],
        spacing=0,
        expand=True,
    )

    root = ft.Stack(
        controls=[
            main_layout,
            sidebar_overlay,
        ],
        expand=True,
    )

    page.add(root)
    page.update()
