import flet as ft
import sqlite3
from datetime import datetime
from pathlib import Path
from security import initialize_security_database, log_event, mask_phone, mask_email


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "kalem_emlak.db"


def _connect():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def _safe_rows(query: str, params=()):
    try:
        with _connect() as connection:
            return [dict(row) for row in connection.execute(query, params).fetchall()]
    except sqlite3.Error:
        return []


def load_customers(employee_id: int):
    rows = _safe_rows(
        """
        SELECT id, name, phone, email, property_type, budget,
               district, status, note, favorite
        FROM customers
        WHERE interested_employee_id = ?
        ORDER BY name COLLATE NOCASE
        """,
        (employee_id,),
    )
    for row in rows:
        row["phone"] = mask_phone(row.get("phone", ""))
        row["email"] = mask_email(row.get("email", ""))
    return rows


def load_properties(employee_id: int):
    return _safe_rows(
        """
        SELECT id, title, listing_type, property_type, price,
               square_meter, district, address, status, note,
               latitude, longitude
        FROM properties
        WHERE assigned_employee_id = ?
        ORDER BY title COLLATE NOCASE
        """,
        (employee_id,),
    )


def load_documents():
    return _safe_rows(
        """
        SELECT id, title, document_type, related_to,
               file_path, note, document_date
        FROM documents
        ORDER BY id DESC
        """
    )


def load_banners():
    return _safe_rows(
        """
        SELECT id, property_name, banner_type, install_date,
               remove_date, responsible_employee, status,
               location_note, photo_path, note
        FROM banners
        ORDER BY id DESC
        """
    )


async def build_employee_panel(page: ft.Page):
    initialize_security_database()
    page.title = "Kalem Emlak - Çalışan Paneli"
    page.bgcolor = ft.Colors.GREY_100
    page.padding = 0

    user_data = page.data if isinstance(page.data, dict) else {}
    employee_id = int(user_data.get("user_id") or 0)
    employee_name = user_data.get("user_name", "Çalışan")
    employee_username = user_data.get("user_username", "")
    employee_email = user_data.get("user_email", "")
    employee_phone = user_data.get("user_phone", "")

    customers = load_customers(employee_id)
    properties = load_properties(employee_id)
    documents = load_documents()
    banners = load_banners()

    log_event(
        employee_id,
        employee_name,
        "employee",
        "Çalışan paneli açıldı",
        "Oturum",
    )

    appointments = []
    selected_page = "Ana Sayfa"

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

    def show_message(message: str, color=ft.Colors.BLUE_700):
        page.show_dialog(
            ft.SnackBar(
                content=ft.Text(message, color=ft.Colors.WHITE),
                bgcolor=color,
            )
        )

    def stat_card(title, value, icon, color):
        return ft.Container(
            content=ft.Row(
                controls=[
                    ft.Container(
                        content=ft.Icon(icon, color=ft.Colors.WHITE),
                        bgcolor=color,
                        width=44,
                        height=44,
                        border_radius=10,
                        alignment=ft.Alignment.CENTER,
                    ),
                    ft.Column(
                        controls=[
                            ft.Text(title, size=12, color=ft.Colors.GREY_600),
                            ft.Text(
                                str(value),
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
            col={"xs": 12, "sm": 6, "md": 3},
        )

    def build_dashboard():
        active_customers = sum(
            1 for item in customers if item.get("status") == "Aktif"
        )
        active_properties = sum(
            1 for item in properties if item.get("status") == "Aktif"
        )
        assigned_banners = [
            item
            for item in banners
            if (item.get("responsible_employee") or "").lower()
            == employee_name.lower()
        ]

        return [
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
                                    f"Hoş geldin, {employee_name}",
                                    size=22,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                ft.Text(
                                    "Çalışan paneli",
                                    color=ft.Colors.GREY_600,
                                ),
                            ],
                            spacing=2,
                        ),
                    ],
                ),
                bgcolor=ft.Colors.WHITE,
                padding=16,
                border_radius=14,
            ),
            ft.ResponsiveRow(
                controls=[
                    stat_card(
                        "Müşteriler",
                        len(customers),
                        ft.Icons.GROUP,
                        ft.Colors.BLUE_700,
                    ),
                    stat_card(
                        "Aktif Müşteriler",
                        active_customers,
                        ft.Icons.PERSON,
                        ft.Colors.GREEN_700,
                    ),
                    stat_card(
                        "Aktif Dükkanlar",
                        active_properties,
                        ft.Icons.STORE,
                        ft.Colors.ORANGE_700,
                    ),
                    stat_card(
                        "Brandalarım",
                        len(assigned_banners),
                        ft.Icons.FLAG,
                        ft.Colors.PURPLE_700,
                    ),
                ],
                spacing=10,
                run_spacing=10,
            ),
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Text(
                            "Hızlı İşlemler",
                            size=18,
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Row(
                            controls=[
                                ft.Button(
                                    content=ft.Text("Müşterilerim"),
                                    on_click=lambda e: page.run_task(
                                        change_page,
                                        "Müşterilerim",
                                    ),
                                ),
                                ft.Button(
                                    content=ft.Text("Dükkanlar"),
                                    on_click=lambda e: page.run_task(
                                        change_page,
                                        "Dükkanlar",
                                    ),
                                ),
                                ft.Button(
                                    content=ft.Text("Brandalarım"),
                                    on_click=lambda e: page.run_task(
                                        change_page,
                                        "Brandalarım",
                                    ),
                                ),
                            ],
                            wrap=True,
                        ),
                    ],
                    spacing=12,
                ),
                bgcolor=ft.Colors.WHITE,
                padding=16,
                border_radius=12,
            ),
        ]

    def build_appointments():
        if not appointments:
            return [
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Icon(
                                ft.Icons.EVENT_BUSY,
                                size=65,
                                color=ft.Colors.GREY_400,
                            ),
                            ft.Text(
                                "Henüz size atanmış randevu yok.",
                                size=18,
                                weight=ft.FontWeight.BOLD,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=35,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            ]

        return [
            ft.Container(
                content=ft.Text(
                    f"{item['date']} {item['time']} - {item['customer']}"
                ),
                bgcolor=ft.Colors.WHITE,
                padding=12,
                border_radius=10,
            )
            for item in appointments
        ]

    def create_security_watermark():
        watermark_text = (
            f"{employee_name} • {employee_username} • "
            f"{datetime.now().strftime('%d.%m.%Y %H:%M:%S')}"
        )

        return ft.Column(
            controls=[
                ft.Text(
                    watermark_text,
                    size=13,
                    weight=ft.FontWeight.BOLD,
                    color=ft.Colors.with_opacity(
                        0.12,
                        ft.Colors.RED_700,
                    ),
                    text_align=ft.TextAlign.CENTER,
                )
                for _ in range(11)
            ],
            alignment=ft.MainAxisAlignment.SPACE_AROUND,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=18,
        )

    def customer_card(item):
        async def close_customer_dialog(e):
            page.pop_dialog()

        async def view_customer(e):
            log_event(
                employee_id,
                employee_name,
                "employee",
                "Müşteri görüntülendi",
                "Müşteri",
                item["id"],
                item["name"],
            )

            page.show_dialog(
                ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Müşteri Bilgileri"),
                    content=ft.Container(
                        content=ft.Stack(
                            controls=[
                                ft.Container(
                                    content=create_security_watermark(),
                                    alignment=ft.Alignment.CENTER,
                                    expand=True,
                                ),
                                ft.Column(
                                    controls=[
                                ft.Row(
                                    controls=[
                                        ft.CircleAvatar(
                                            content=ft.Text(
                                                item["name"][:1].upper(),
                                                color=ft.Colors.WHITE,
                                            ),
                                            bgcolor=ft.Colors.BLUE_700,
                                        ),
                                        ft.Column(
                                            controls=[
                                                ft.Text(
                                                    item["name"],
                                                    size=18,
                                                    weight=ft.FontWeight.BOLD,
                                                ),
                                                ft.Text(
                                                    item.get("status") or "",
                                                    color=ft.Colors.GREY_600,
                                                ),
                                            ],
                                            spacing=2,
                                            expand=True,
                                        ),
                                    ],
                                ),
                                ft.Divider(),
                                ft.Text(
                                    f"Telefon: {item.get('phone') or '-'}"
                                ),
                                ft.Text(
                                    f"E-posta: {item.get('email') or '-'}"
                                ),
                                ft.Text(
                                    f"İlgilendiği mülk: "
                                    f"{item.get('property_type') or '-'}"
                                ),
                                ft.Text(
                                    f"Bölge: {item.get('district') or '-'}"
                                ),
                                ft.Text(
                                    f"Bütçe: {item.get('budget') or '-'}"
                                ),
                                ft.Text(
                                    f"Not: {item.get('note') or 'Not eklenmedi'}"
                                ),
                                ft.Container(
                                    content=ft.Text(
                                        (
                                            "Bu ekran kişiye özel güvenlik "
                                            "damgası içerir. Görüntüleme tarih ve "
                                            "saat bilgisiyle kayıt altındadır."
                                        ),
                                        size=11,
                                        color=ft.Colors.ORANGE_700,
                                    ),
                                    bgcolor=ft.Colors.ORANGE_50,
                                    padding=10,
                                    border_radius=8,
                                ),
                                    ],
                                    tight=True,
                                    spacing=10,
                                    scroll=ft.ScrollMode.AUTO,
                                ),
                            ],
                            expand=True,
                        ),
                        width=460,
                        height=430,
                    ),
                    actions=[
                        ft.Button(
                            content=ft.Text("Kapat"),
                            on_click=close_customer_dialog,
                        ),
                    ],
                )
            )

        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.CircleAvatar(
                                content=ft.Text(
                                    item["name"][:1].upper(),
                                    color=ft.Colors.WHITE,
                                ),
                                bgcolor=ft.Colors.BLUE_700,
                            ),
                            ft.Column(
                                controls=[
                                    ft.Text(
                                        item["name"],
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        item.get("property_type") or "",
                                        size=12,
                                        color=ft.Colors.GREY_600,
                                    ),
                                ],
                                expand=True,
                                spacing=2,
                            ),
                        ],
                    ),
                    ft.Text(f"Telefon: {item.get('phone') or '-'}"),
                    ft.Text(f"Bölge: {item.get('district') or '-'}"),
                    ft.Text(f"Bütçe: {item.get('budget') or '-'}"),
                    ft.Text(
                        item.get("note") or "Not eklenmedi",
                        size=12,
                        color=ft.Colors.GREY_600,
                    ),
                    ft.Row(
                        controls=[
                            ft.Button(
                                content=ft.Row(
                                    controls=[
                                        ft.Icon(ft.Icons.VISIBILITY, size=18),
                                        ft.Text("Müşteriyi Görüntüle"),
                                    ],
                                    tight=True,
                                ),
                                on_click=view_customer,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.END,
                    ),
                ],
                spacing=8,
            ),
            bgcolor=ft.Colors.WHITE,
            padding=14,
            border_radius=12,
        )

    def build_customers():
        if not customers:
            return [
                ft.Container(
                    content=ft.Text(
                        "Müşteri kaydı bulunmuyor.",
                        size=18,
                        weight=ft.FontWeight.BOLD,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=35,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            ]
        return [customer_card(item) for item in customers]

    def property_card(item):
        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.STORE,
                                color=ft.Colors.BLUE_700,
                            ),
                            ft.Column(
                                controls=[
                                    ft.Text(
                                        item["title"],
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        f"{item['listing_type']} • "
                                        f"{item['property_type']}",
                                        size=12,
                                        color=ft.Colors.GREY_600,
                                    ),
                                ],
                                expand=True,
                                spacing=2,
                            ),
                            ft.Text(
                                item.get("status") or "",
                                color=ft.Colors.GREEN_700,
                            ),
                        ],
                    ),
                    ft.Text(f"Fiyat: {item.get('price') or '-'}"),
                    ft.Text(f"Metrekare: {item.get('square_meter') or '-'}"),
                    ft.Text(f"Bölge: {item.get('district') or '-'}"),
                    ft.Text(f"Adres: {item.get('address') or '-'}"),
                ],
                spacing=8,
            ),
            bgcolor=ft.Colors.WHITE,
            padding=14,
            border_radius=12,
        )

    def build_properties():
        active = [item for item in properties if item.get("status") == "Aktif"]
        if not active:
            return [
                ft.Container(
                    content=ft.Text(
                        "Aktif dükkan bulunmuyor.",
                        size=18,
                        weight=ft.FontWeight.BOLD,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=35,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            ]
        return [property_card(item) for item in active]

    def build_map_info():
        mapped = [
            item
            for item in properties
            if item.get("latitude") is not None
            and item.get("longitude") is not None
        ]

        return [
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Icon(
                            ft.Icons.MAP,
                            size=64,
                            color=ft.Colors.BLUE_700,
                        ),
                        ft.Text(
                            "Dükkan Haritası",
                            size=20,
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(
                            f"Haritada gösterilebilir {len(mapped)} dükkan var.",
                            color=ft.Colors.GREY_600,
                        ),
                        ft.Text(
                            "Detaylı interaktif harita yönetici panelindeki "
                            "ortak harita modülüyle bağlanacak.",
                            text_align=ft.TextAlign.CENTER,
                        ),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                bgcolor=ft.Colors.WHITE,
                padding=35,
                border_radius=12,
            )
        ]

    def build_documents():
        visible_documents = [
            item
            for item in documents
            if employee_name.lower()
            in (item.get("related_to") or "").lower()
        ]

        if not visible_documents:
            return [
                ft.Container(
                    content=ft.Text(
                        "Size atanmış doküman bulunmuyor.",
                        size=18,
                        weight=ft.FontWeight.BOLD,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=35,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            ]

        return [
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Text(
                            item["title"],
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(item.get("document_type") or ""),
                        ft.Text(item.get("document_date") or "Tarih yok"),
                    ],
                    spacing=5,
                ),
                bgcolor=ft.Colors.WHITE,
                padding=12,
                border_radius=10,
            )
            for item in visible_documents
        ]

    def build_banners():
        assigned = [
            item
            for item in banners
            if (item.get("responsible_employee") or "").lower()
            == employee_name.lower()
        ]

        if not assigned:
            return [
                ft.Container(
                    content=ft.Text(
                        "Size atanmış branda bulunmuyor.",
                        size=18,
                        weight=ft.FontWeight.BOLD,
                    ),
                    bgcolor=ft.Colors.WHITE,
                    padding=35,
                    border_radius=12,
                    alignment=ft.Alignment.CENTER,
                )
            ]

        return [
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Text(
                            item["property_name"],
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(f"Tür: {item.get('banner_type') or '-'}"),
                        ft.Text(f"Durum: {item.get('status') or '-'}"),
                        ft.Text(
                            f"Konum: {item.get('location_note') or '-'}"
                        ),
                    ],
                    spacing=6,
                ),
                bgcolor=ft.Colors.WHITE,
                padding=12,
                border_radius=10,
            )
            for item in assigned
        ]

    def build_profile():
        async def go_home(e):
            await change_page("Ana Sayfa")

        return [
            ft.Row(
                controls=[
                    ft.Text(
                        "Çalışan Profili",
                        size=22,
                        weight=ft.FontWeight.BOLD,
                    ),
                    ft.Container(expand=True),
                    ft.TextButton(
                        content=ft.Row(
                            controls=[
                                ft.Icon(ft.Icons.HOME, size=18),
                                ft.Text("Ana Sayfa"),
                            ],
                            tight=True,
                        ),
                        on_click=go_home,
                    ),
                ],
            ),
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.CircleAvatar(
                            content=ft.Icon(
                                ft.Icons.PERSON,
                                color=ft.Colors.WHITE,
                                size=42,
                            ),
                            bgcolor=ft.Colors.BLUE_700,
                            radius=48,
                        ),
                        ft.Text(
                            employee_name,
                            size=20,
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(
                            "Çalışan",
                            color=ft.Colors.GREY_600,
                        ),
                        ft.Divider(),
                        ft.Text(f"Kullanıcı adı: {employee_username}"),
                        ft.Text(f"E-posta: {employee_email or '-'}"),
                        ft.Text(f"Telefon: {employee_phone or '-'}"),
                        ft.Text(
                            "Profil bilgileri yalnızca yönetici tarafından "
                            "değiştirilebilir.",
                            color=ft.Colors.ORANGE_700,
                            text_align=ft.TextAlign.CENTER,
                        ),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=10,
                ),
                bgcolor=ft.Colors.WHITE,
                padding=24,
                border_radius=14,
            )
        ]

    page_builders = {
        "Ana Sayfa": build_dashboard,
        "Randevularım": build_appointments,
        "Müşterilerim": build_customers,
        "Dükkanlar": build_properties,
        "Dükkan Haritası": build_map_info,
        "Dokümanlarım": build_documents,
        "Brandalarım": build_banners,
        "Profil": build_profile,
    }

    async def change_page(title: str):
        nonlocal selected_page

        builder = page_builders.get(title)

        if builder is None:
            show_message(
                f"{title} sayfası bulunamadı.",
                ft.Colors.RED_700,
            )
            return

        selected_page = title
        page_title.value = title
        content_area.controls.clear()
        content_area.controls.extend(builder())
        sidebar.visible = False
        page.update()

    def menu_item(title, icon):
        async def click(e):
            await change_page(title)

        return ft.ListTile(
            leading=ft.Icon(icon),
            title=ft.Text(title),
            on_click=click,
        )

    async def open_sidebar(e):
        sidebar.visible = True
        page.update()

    async def close_sidebar(e):
        sidebar.visible = False
        page.update()

    sidebar = ft.Container(
        content=ft.Column(
            controls=[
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
                                        "Çalışan Paneli",
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        employee_name,
                                        size=12,
                                        color=ft.Colors.GREY_600,
                                    ),
                                ],
                                expand=True,
                                spacing=2,
                            ),
                            ft.IconButton(
                                icon=ft.Icons.CLOSE,
                                on_click=close_sidebar,
                            ),
                        ],
                    ),
                    padding=16,
                ),
                ft.Divider(height=1),
                menu_item("Ana Sayfa", ft.Icons.HOME),
                menu_item("Randevularım", ft.Icons.CALENDAR_MONTH),
                menu_item("Müşterilerim", ft.Icons.GROUP),
                menu_item("Dükkanlar", ft.Icons.STORE),
                menu_item("Dükkan Haritası", ft.Icons.MAP),
                menu_item("Dokümanlarım", ft.Icons.DESCRIPTION),
                menu_item("Brandalarım", ft.Icons.FLAG),
                menu_item("Profil", ft.Icons.ACCOUNT_CIRCLE),
            ],
            scroll=ft.ScrollMode.AUTO,
            spacing=0,
        ),
        width=340,
        bgcolor=ft.Colors.WHITE,
        visible=False,
        shadow=ft.BoxShadow(
            blur_radius=18,
            color=ft.Colors.with_opacity(0.18, ft.Colors.BLACK),
            offset=ft.Offset(4, 0),
        ),
    )

    async def open_profile(e):
        await change_page("Profil")

    header = ft.Container(
        content=ft.Row(
            controls=[
                ft.IconButton(
                    icon=ft.Icons.MENU,
                    on_click=open_sidebar,
                ),
                ft.Image(
                    src="kalem_logo_v2.png",
                    width=55,
                    height=38,
                    fit="contain",
                ),
                page_title,
                ft.Container(expand=True),
                ft.GestureDetector(
                    content=ft.Row(
                        controls=[
                            ft.Text(
                                employee_name,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.CircleAvatar(
                                content=ft.Text(
                                    "".join(
                                        part[0].upper()
                                        for part in employee_name.split()
                                        if part
                                    )[:2] or "Ç",
                                    color=ft.Colors.WHITE,
                                ),
                                bgcolor=ft.Colors.BLUE_700,
                            ),
                        ],
                        spacing=8,
                    ),
                    on_tap=open_profile,
                    mouse_cursor=ft.MouseCursor.CLICK,
                ),
            ],
        ),
        bgcolor=ft.Colors.WHITE,
        padding=ft.Padding.symmetric(horizontal=14, vertical=10),
    )

    main_layout = ft.Column(
        controls=[
            header,
            ft.Container(
                content=content_area,
                padding=16,
                expand=True,
            ),
        ],
        expand=True,
        spacing=0,
    )

    root = ft.Stack(
        controls=[
            main_layout,
            sidebar,
        ],
        expand=True,
    )

    page.add(root)
    await change_page("Ana Sayfa")
