import flet as ft
import sqlite3
from pathlib import Path

try:
    import flet_map as ftm
except ImportError:
    ftm = None

from security import initialize_security_database, log_event

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "kalem_emlak.db"


def _rows(query, params=()):
    try:
        with sqlite3.connect(DB_PATH) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(r) for r in connection.execute(query, params).fetchall()]
    except sqlite3.Error:
        return []


def load_assigned_appointments(employee_id):
    return _rows(
        """
        SELECT id, customer, phone, date, time,
               property_name AS property, note, status
        FROM appointments
        WHERE assigned_employee_id = ?
        ORDER BY date, time
        """,
        (employee_id,),
    )


def load_assigned_banners(employee_name):
    return _rows(
        """
        SELECT id, property_name, banner_type, install_date,
               remove_date, responsible_employee, status,
               location_note, photo_path, note
        FROM banners
        WHERE LOWER(TRIM(responsible_employee)) = LOWER(TRIM(?))
        ORDER BY id DESC
        """,
        (employee_name,),
    )


def load_map_properties():
    return _rows(
        """
        SELECT id, title, listing_type, property_type,
               district, address, latitude, longitude, status
        FROM properties
        WHERE latitude IS NOT NULL AND longitude IS NOT NULL
        ORDER BY title COLLATE NOCASE
        """
    )


async def build_brandaci_panel(page: ft.Page):
    initialize_security_database()
    data = page.data if isinstance(page.data, dict) else {}
    employee_id = int(data.get("user_id") or 0)
    employee_name = data.get("user_name", "Brandacı")

    page.title = "Kalem Emlak - Brandacı Paneli"
    page.bgcolor = ft.Colors.GREY_100
    page.padding = 0

    appointments = load_assigned_appointments(employee_id)
    banners = load_assigned_banners(employee_name)
    properties = load_map_properties()

    log_event(
        employee_id, employee_name, "employee",
        "Brandacı paneli açıldı", "Oturum"
    )

    page_title = ft.Text(
        "Ana Sayfa", size=22, weight=ft.FontWeight.BOLD,
        color=ft.Colors.BLUE_GREY_900
    )
    content = ft.Column(controls=[], expand=True, scroll=ft.ScrollMode.AUTO)

    def stat_card(title, value, icon, color):
        return ft.Container(
            content=ft.Row(
                controls=[
                    ft.Container(
                        content=ft.Icon(icon, color=ft.Colors.WHITE),
                        bgcolor=color, width=44, height=44,
                        border_radius=10, alignment=ft.Alignment.CENTER,
                    ),
                    ft.Column(
                        controls=[
                            ft.Text(title, size=12, color=ft.Colors.GREY_600),
                            ft.Text(str(value), size=22, weight=ft.FontWeight.BOLD),
                        ],
                        spacing=1,
                    ),
                ]
            ),
            bgcolor=ft.Colors.WHITE, padding=12, border_radius=12,
            col={"xs": 12, "sm": 4},
        )

    def dashboard():
        return [
            ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Image(src="kalem_logo_v2.png", width=95, height=60, fit="contain"),
                        ft.Column(
                            controls=[
                                ft.Text(
                                    f"Hoş geldin, {employee_name}",
                                    size=22, weight=ft.FontWeight.BOLD
                                ),
                                ft.Text(
                                    "Brandacı Paneli • Sadece size atanan işler",
                                    color=ft.Colors.GREY_600,
                                ),
                            ],
                            spacing=2,
                        ),
                    ]
                ),
                bgcolor=ft.Colors.WHITE, padding=16, border_radius=14,
            ),
            ft.ResponsiveRow(
                controls=[
                    stat_card("Randevularım", len(appointments), ft.Icons.EVENT, ft.Colors.BLUE_700),
                    stat_card("Brandalarım", len(banners), ft.Icons.FLAG, ft.Colors.PURPLE_700),
                    stat_card("Haritadaki Dükkanlar", len(properties), ft.Icons.MAP, ft.Colors.ORANGE_700),
                ],
                spacing=10, run_spacing=10,
            ),
            ft.Container(
                content=ft.Text(
                    "Bu hesap müşteri listesi, dokümanlar, raporlar ve diğer çalışanların bilgilerine erişemez.",
                    color=ft.Colors.BLUE_GREY_700,
                ),
                bgcolor=ft.Colors.BLUE_50, padding=14, border_radius=10,
            ),
        ]

    def appointment_page():
        if not appointments:
            return [ft.Container(
                content=ft.Text("Size atanmış randevu bulunmuyor."),
                bgcolor=ft.Colors.WHITE, padding=25, border_radius=12
            )]
        return [
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Row(
                            controls=[
                                ft.Icon(ft.Icons.EVENT, color=ft.Colors.BLUE_700),
                                ft.Text(f"{a['date']} • {a['time']}", weight=ft.FontWeight.BOLD),
                                ft.Container(expand=True),
                                ft.Text(a["status"], color=ft.Colors.BLUE_GREY_700),
                            ]
                        ),
                        ft.Text(a["customer"], weight=ft.FontWeight.BOLD),
                        ft.Text(f"Dükkan: {a['property']}"),
                        ft.Text(a.get("note") or "Not yok", size=12, color=ft.Colors.GREY_600),
                    ],
                    spacing=6,
                ),
                bgcolor=ft.Colors.WHITE, padding=14, border_radius=12,
            )
            for a in appointments
        ]

    def banner_page():
        if not banners:
            return [ft.Container(
                content=ft.Text("Size atanmış branda bulunmuyor."),
                bgcolor=ft.Colors.WHITE, padding=25, border_radius=12
            )]
        return [
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Row(
                            controls=[
                                ft.Icon(ft.Icons.FLAG, color=ft.Colors.PURPLE_700),
                                ft.Text(b["property_name"], weight=ft.FontWeight.BOLD, expand=True),
                                ft.Text(b["status"]),
                            ]
                        ),
                        ft.Text(f"Branda: {b['banner_type']}"),
                        ft.Text(f"Konum: {b.get('location_note') or '-'}"),
                        ft.Text(f"Asılma: {b.get('install_date') or '-'}"),
                        ft.Text(f"Kaldırma: {b.get('remove_date') or '-'}"),
                        ft.Text(b.get("note") or "Not yok", size=12, color=ft.Colors.GREY_600),
                    ],
                    spacing=6,
                ),
                bgcolor=ft.Colors.WHITE, padding=14, border_radius=12,
            )
            for b in banners
        ]

    def map_page():
        if ftm is None:
            return [ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Icon(ft.Icons.MAP, size=60, color=ft.Colors.ORANGE_700),
                        ft.Text("Harita paketi kurulu değil.", weight=ft.FontWeight.BOLD),
                        ft.Text("py -m pip install flet-map"),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                bgcolor=ft.Colors.WHITE, padding=30, border_radius=12
            )]

        if not properties:
            return [ft.Container(
                content=ft.Text("Haritada gösterilecek koordinatlı dükkan bulunmuyor."),
                bgcolor=ft.Colors.WHITE, padding=25, border_radius=12
            )]

        markers = []
        for p in properties:
            async def marker_click(e, item=p):
                page.show_dialog(
                    ft.AlertDialog(
                        modal=True,
                        title=ft.Text(item["title"]),
                        content=ft.Column(
                            controls=[
                                ft.Text(f"{item['listing_type']} • {item['property_type']}"),
                                ft.Text(f"Bölge: {item.get('district') or '-'}"),
                                ft.Text(item.get("address") or "Adres belirtilmedi"),
                            ],
                            tight=True,
                        ),
                        actions=[ft.TextButton("Kapat", on_click=lambda e: page.pop_dialog())],
                    )
                )

            markers.append(
                ftm.Marker(
                    coordinates=ftm.MapLatitudeLongitude(
                        float(p["latitude"]), float(p["longitude"])
                    ),
                    content=ft.IconButton(
                        icon=ft.Icons.LOCATION_ON,
                        icon_color=ft.Colors.RED_700,
                        data=p["id"],
                        on_click=marker_click,
                    ),
                )
            )

        first = properties[0]
        map_control = ftm.Map(
            initial_center=ftm.MapLatitudeLongitude(
                float(first["latitude"]), float(first["longitude"])
            ),
            initial_zoom=12,
            interaction_configuration=ftm.InteractionConfiguration(
                flags=ftm.InteractionFlag.ALL
            ),
            layers=[
                ftm.TileLayer(
                    url_template="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
                ),
                ftm.MarkerLayer(markers=markers),
            ],
            expand=True,
        )
        return [ft.Container(
            content=map_control, height=620, border_radius=12,
            clip_behavior=ft.ClipBehavior.HARD_EDGE
        )]

    builders = {
        "Ana Sayfa": dashboard,
        "Randevularım": appointment_page,
        "Brandalarım": banner_page,
        "Dükkan Haritası": map_page,
    }

    async def change_page(title):
        page_title.value = title
        content.controls.clear()
        content.controls.extend(builders[title]())
        sidebar.visible = False
        page.update()

    def menu_item(title, icon):
        async def click(e):
            await change_page(title)
        return ft.ListTile(
            leading=ft.Icon(icon), title=ft.Text(title), on_click=click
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
                    content=ft.Column(
                        controls=[
                            ft.Row(
                                controls=[
                                    ft.Image(src="kalem_logo_v2.png", width=90, height=55, fit="contain"),
                                    ft.IconButton(icon=ft.Icons.CLOSE, on_click=close_sidebar),
                                ],
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            ),
                            ft.Text(employee_name, weight=ft.FontWeight.BOLD),
                            ft.Text("Brandacı", color=ft.Colors.PURPLE_700),
                        ]
                    ),
                    padding=16,
                ),
                ft.Divider(height=1),
                menu_item("Ana Sayfa", ft.Icons.HOME),
                menu_item("Randevularım", ft.Icons.CALENDAR_MONTH),
                menu_item("Brandalarım", ft.Icons.FLAG),
                menu_item("Dükkan Haritası", ft.Icons.MAP),
            ],
            spacing=0,
            scroll=ft.ScrollMode.AUTO,
        ),
        width=330, bgcolor=ft.Colors.WHITE, visible=False,
        shadow=ft.BoxShadow(
            blur_radius=18,
            color=ft.Colors.with_opacity(0.18, ft.Colors.BLACK),
            offset=ft.Offset(4, 0),
        ),
    )

    header = ft.Container(
        content=ft.Row(
            controls=[
                ft.IconButton(icon=ft.Icons.MENU, on_click=open_sidebar),
                ft.Image(src="kalem_logo_v2.png", width=55, height=38, fit="contain"),
                page_title,
                ft.Container(expand=True),
                ft.Text(employee_name, weight=ft.FontWeight.BOLD),
            ]
        ),
        bgcolor=ft.Colors.WHITE,
        padding=ft.Padding.symmetric(horizontal=14, vertical=10),
    )

    page.add(
        ft.Stack(
            controls=[
                ft.Column(
                    controls=[
                        header,
                        ft.Container(content=content, padding=16, expand=True),
                    ],
                    expand=True, spacing=0,
                ),
                sidebar,
            ],
            expand=True,
        )
    )
    await change_page("Ana Sayfa")
