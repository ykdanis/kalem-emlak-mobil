import flet as ft
import sqlite3
import json
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import flet_map as ftm
except ImportError:
    ftm = None

from security import initialize_security_database, log_event

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "kalem_emlak.db"


def db():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def rows(sql, params=()):
    try:
        with db() as c:
            return [dict(r) for r in c.execute(sql, params).fetchall()]
    except sqlite3.Error:
        return []


def ensure_tables():
    with db() as c:
        # appointments
        c.execute("""
            CREATE TABLE IF NOT EXISTS appointments(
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
        """)
        # customer category migration
        customer_cols = {r[1] for r in c.execute("PRAGMA table_info(customers)").fetchall()}
        if "customer_category" not in customer_cols:
            c.execute("ALTER TABLE customers ADD COLUMN customer_category TEXT NOT NULL DEFAULT 'Yeni'")
        # property assignment migration
        prop_cols = {r[1] for r in c.execute("PRAGMA table_info(properties)").fetchall()}
        if "assigned_employee_id" not in prop_cols:
            c.execute("ALTER TABLE properties ADD COLUMN assigned_employee_id INTEGER")
        c.commit()


def get_employees():
    return rows("""
        SELECT id, full_name AS name, position
        FROM employee_accounts
        WHERE is_active=1
        ORDER BY full_name COLLATE NOCASE
    """)


def get_customers():
    return rows("""
        SELECT c.*, e.full_name AS interested_employee_name
        FROM customers c
        LEFT JOIN employee_accounts e ON e.id=c.interested_employee_id
        ORDER BY c.name COLLATE NOCASE
    """)


def get_appointments():
    return rows("""
        SELECT a.id, a.customer, a.phone, a.date, a.time,
               a.property_name AS property, a.note, a.status,
               a.assigned_employee_id,
               e.full_name AS assigned_employee_name
        FROM appointments a
        LEFT JOIN employee_accounts e ON e.id=a.assigned_employee_id
        ORDER BY a.id DESC
    """)


def get_properties():
    return rows("""
        SELECT p.*, e.full_name AS assigned_employee_name
        FROM properties p
        LEFT JOIN employee_accounts e ON e.id=p.assigned_employee_id
        ORDER BY p.title COLLATE NOCASE
    """)


def get_banners():
    return rows("SELECT * FROM banners ORDER BY id DESC")


def get_documents():
    return rows("""
        SELECT id, title, document_type, related_to, note, document_date
        FROM documents
        ORDER BY id DESC
    """)


def geocode(address):
    q = urllib.parse.urlencode({
        "q": address, "format": "jsonv2", "limit": 1, "countrycodes": "tr"
    })
    req = urllib.request.Request(
        f"https://nominatim.openstreetmap.org/search?{q}",
        headers={"User-Agent": "KalemEmlak/1.0", "Accept-Language": "tr"},
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        data = json.loads(r.read().decode("utf-8"))
    if not data:
        return None
    return float(data[0]["lat"]), float(data[0]["lon"])


async def build_sekreter_panel(page: ft.Page):
    ensure_tables()
    initialize_security_database()

    ud = page.data if isinstance(page.data, dict) else {}
    uid = int(ud.get("user_id") or 0)
    uname = ud.get("user_name", "Sekreter")

    page.title = "Kalem Emlak - Sekreter Paneli"
    page.bgcolor = ft.Colors.GREY_100
    page.padding = 0

    state = {
        "customers": [], "appointments": [], "properties": [],
        "banners": [], "documents": [], "employees": []
    }

    def reload():
        state["employees"] = get_employees()
        state["customers"] = get_customers()
        state["appointments"] = get_appointments()
        state["properties"] = get_properties()
        state["banners"] = get_banners()
        state["documents"] = get_documents()

    reload()
    log_event(uid, uname, "employee", "Sekreter paneli açıldı", "Oturum")

    title = ft.Text("Ana Sayfa", size=22, weight=ft.FontWeight.BOLD)
    body = ft.Column([], expand=True, scroll=ft.ScrollMode.AUTO)

    def snack(msg, color=ft.Colors.BLUE_700):
        page.show_dialog(ft.SnackBar(
            content=ft.Text(msg, color=ft.Colors.WHITE), bgcolor=color
        ))

    def stat(label, value, icon, color):
        return ft.Container(
            content=ft.Row([
                ft.Container(
                    content=ft.Icon(icon, color=ft.Colors.WHITE),
                    bgcolor=color, width=42, height=42,
                    border_radius=10, alignment=ft.Alignment.CENTER
                ),
                ft.Column([
                    ft.Text(label, size=12, color=ft.Colors.GREY_600),
                    ft.Text(str(value), size=20, weight=ft.FontWeight.BOLD)
                ], spacing=1)
            ]),
            bgcolor=ft.Colors.WHITE, padding=12, border_radius=12,
            col={"xs": 12, "sm": 6, "md": 4}
        )

    def dashboard():
        return [
            ft.Container(
                content=ft.Row([
                    ft.Image(src="kalem_logo_v2.png", width=95, height=60, fit="contain"),
                    ft.Column([
                        ft.Text(f"Hoş geldin, {uname}", size=22, weight=ft.FontWeight.BOLD),
                        ft.Text("Sekreter Paneli", color=ft.Colors.GREY_600)
                    ], spacing=2)
                ]),
                bgcolor=ft.Colors.WHITE, padding=16, border_radius=14
            ),
            ft.ResponsiveRow([
                stat("Müşteriler", len(state["customers"]), ft.Icons.GROUP, ft.Colors.BLUE_700),
                stat("Randevular", len(state["appointments"]), ft.Icons.CALENDAR_MONTH, ft.Colors.ORANGE_700),
                stat("Dükkanlar", len(state["properties"]), ft.Icons.STORE, ft.Colors.GREEN_700),
                stat("Brandalar", len(state["banners"]), ft.Icons.FLAG, ft.Colors.PURPLE_700),
                stat("Dokümanlar", len(state["documents"]), ft.Icons.DESCRIPTION, ft.Colors.BLUE_GREY_700),
            ], spacing=10, run_spacing=10)
        ]

    def employee_options():
        opts = [ft.DropdownOption(key="", text="Personel seçilmedi")]
        for e in state["employees"]:
            opts.append(ft.DropdownOption(
                key=str(e["id"]), text=f"{e['name']} - {e.get('position') or ''}"
            ))
        return opts

    def customer_form():
        name = ft.TextField(label="Ad Soyad")
        phone = ft.TextField(label="Telefon")
        email = ft.TextField(label="E-posta")
        ptype = ft.Dropdown(
            label="İlgilendiği Gayrimenkul", value="Satılık Dükkan",
            options=[ft.DropdownOption(key=x, text=x) for x in
                     ["Satılık Dükkan","Kiralık Dükkan","Satılık Ofis","Kiralık Ofis","Satılık Arsa","Diğer"]]
        )
        budget = ft.TextField(label="Bütçe")
        district = ft.TextField(label="İlçe / Bölge")
        category = ft.Dropdown(
            label="Müşteri Niteliği", value="Yeni",
            options=[ft.DropdownOption(key=x, text=x) for x in ["VIP","Potansiyelli","Yeni"]]
        )
        emp = ft.Dropdown(label="İlgilenen Personel", value="", options=employee_options())
        note = ft.TextField(label="Not", multiline=True, min_lines=2, max_lines=4)

        async def save(e):
            if not (name.value or "").strip() or not (phone.value or "").strip():
                snack("Ad soyad ve telefon zorunludur.", ft.Colors.RED_700); return
            try:
                with db() as c:
                    cur = c.execute("""
                        INSERT INTO customers(
                            name, phone, email, property_type, budget, district,
                            status, note, interested_employee_id, customer_category
                        ) VALUES (?, ?, ?, ?, ?, ?, 'Aktif', ?, ?, ?)
                    """, (
                        name.value.strip(), phone.value.strip(), (email.value or "").strip(),
                        ptype.value or "Satılık Dükkan", (budget.value or "").strip(),
                        (district.value or "").strip(), (note.value or "").strip(),
                        int(emp.value) if emp.value else None, category.value or "Yeni"
                    ))
                    c.commit()
                    new_id = cur.lastrowid
                log_event(uid, uname, "employee", "Müşteri oluşturuldu", "Müşteri", new_id, name.value.strip())
            except sqlite3.IntegrityError:
                snack("Bu telefon numarası zaten kayıtlı.", ft.Colors.RED_700); return
            reload(); page.pop_dialog(); await go("Müşteriler"); snack("Müşteri eklendi.", ft.Colors.GREEN_700)

        page.show_dialog(ft.AlertDialog(
            modal=True, title=ft.Text("Yeni Müşteri"),
            content=ft.Container(
                content=ft.Column([name,phone,email,ptype,budget,district,category,emp,note],
                                  tight=True, scroll=ft.ScrollMode.AUTO, spacing=10),
                width=500, height=560
            ),
            actions=[
                ft.TextButton(content=ft.Text("İptal"), on_click=lambda e: page.pop_dialog()),
                ft.Button(content=ft.Text("Kaydet"), on_click=save)
            ]
        ))

    def customers_page():
        async def add(e): customer_form()
        controls = [ft.Row([
            ft.Text("Müşteriler", size=20, weight=ft.FontWeight.BOLD),
            ft.Button(content=ft.Row([ft.Icon(ft.Icons.PERSON_ADD), ft.Text("Yeni Müşteri")], tight=True), on_click=add)
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)]
        for c in state["customers"]:
            controls.append(ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text(c["name"], weight=ft.FontWeight.BOLD, expand=True),
                        ft.Text(c.get("customer_category") or "Yeni")
                    ]),
                    ft.Text(f"Telefon: {c.get('phone') or '-'}"),
                    ft.Text(f"Bölge: {c.get('district') or '-'}"),
                    ft.Text(f"İlgilenen: {c.get('interested_employee_name') or 'Atanmadı'}")
                ], spacing=6),
                bgcolor=ft.Colors.WHITE, padding=14, border_radius=12
            ))
        return controls

    def appointment_form(item=None):
        customer = ft.TextField(label="Müşteri", value=item["customer"] if item else "")
        phone = ft.TextField(label="Telefon", value=item["phone"] if item else "")
        date = ft.TextField(label="Tarih", hint_text="10.08.2026", value=item["date"] if item else "")
        time = ft.TextField(label="Saat", hint_text="14:30", value=item["time"] if item else "")
        prop = ft.TextField(label="Dükkan / Gayrimenkul", value=item["property"] if item else "")
        emp = ft.Dropdown(
            label="Atanan Personel",
            value=str(item["assigned_employee_id"]) if item and item.get("assigned_employee_id") else "",
            options=employee_options()
        )
        status = ft.Dropdown(
            label="Durum", value=item["status"] if item else "Bekliyor",
            options=[ft.DropdownOption(key=x,text=x) for x in ["Bekliyor","Onaylandı","Tamamlandı","İptal Edildi"]]
        )
        note = ft.TextField(label="Not", value=item["note"] if item else "", multiline=True, min_lines=2, max_lines=4)

        async def save(e):
            if not all([(customer.value or "").strip(), (date.value or "").strip(),
                        (time.value or "").strip(), (prop.value or "").strip()]):
                snack("Müşteri, tarih, saat ve dükkan zorunludur.", ft.Colors.RED_700); return
            data = (
                customer.value.strip(), (phone.value or "").strip(), date.value.strip(),
                time.value.strip(), prop.value.strip(), (note.value or "").strip(),
                status.value or "Bekliyor", int(emp.value) if emp.value else None
            )
            with db() as c:
                if item:
                    c.execute("""
                        UPDATE appointments SET customer=?,phone=?,date=?,time=?,property_name=?,
                        note=?,status=?,assigned_employee_id=? WHERE id=?
                    """, data + (item["id"],))
                    aid = item["id"]
                else:
                    cur = c.execute("""
                        INSERT INTO appointments(customer,phone,date,time,property_name,note,status,assigned_employee_id)
                        VALUES(?,?,?,?,?,?,?,?)
                    """, data)
                    aid = cur.lastrowid
                c.commit()
            log_event(uid, uname, "employee",
                      "Randevu güncellendi" if item else "Randevu oluşturuldu",
                      "Randevu", aid, customer.value.strip())
            reload(); page.pop_dialog(); await go("Randevular"); snack("Randevu kaydedildi.", ft.Colors.GREEN_700)

        page.show_dialog(ft.AlertDialog(
            modal=True, title=ft.Text("Randevuyu Düzenle" if item else "Yeni Randevu"),
            content=ft.Container(
                content=ft.Column([customer,phone,date,time,prop,emp,status,note],
                                  tight=True, scroll=ft.ScrollMode.AUTO, spacing=10),
                width=500, height=540
            ),
            actions=[
                ft.TextButton(content=ft.Text("İptal"), on_click=lambda e: page.pop_dialog()),
                ft.Button(content=ft.Text("Kaydet"), on_click=save)
            ]
        ))

    def appointments_page():
        async def add(e): appointment_form()
        controls = [ft.Row([
            ft.Text("Randevular", size=20, weight=ft.FontWeight.BOLD),
            ft.Button(content=ft.Row([ft.Icon(ft.Icons.ADD), ft.Text("Yeni Randevu")], tight=True), on_click=add)
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)]
        for a in state["appointments"]:
            async def edit(e, item=a): appointment_form(item)
            controls.append(ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text(a["customer"], weight=ft.FontWeight.BOLD, expand=True),
                        ft.Text(a["status"])
                    ]),
                    ft.Text(f"{a['date']} • {a['time']}"),
                    ft.Text(f"Dükkan: {a['property']}"),
                    ft.Text(f"Atanan: {a.get('assigned_employee_name') or 'Atanmadı'}"),
                    ft.TextButton(content=ft.Text("Düzenle / Personel Ata"), on_click=edit)
                ], spacing=6),
                bgcolor=ft.Colors.WHITE, padding=14, border_radius=12
            ))
        return controls

    def property_form():
        title_i=ft.TextField(label="İlan Başlığı")
        listing=ft.Dropdown(label="İlan Türü", value="Satılık",
                            options=[ft.DropdownOption(key=x,text=x) for x in ["Satılık","Kiralık"]])
        ptype=ft.Dropdown(label="Gayrimenkul Türü", value="Dükkan",
                          options=[ft.DropdownOption(key=x,text=x) for x in ["Dükkan","Ofis","Mağaza","Depo","Arsa","Diğer"]])
        price=ft.TextField(label="Fiyat"); sqm=ft.TextField(label="Metrekare")
        district=ft.TextField(label="İlçe / Bölge")
        address=ft.TextField(label="Açık Adres", multiline=True, min_lines=2, max_lines=3)
        emp=ft.Dropdown(label="İlgilenen Personel", value="", options=employee_options())
        note=ft.TextField(label="Not", multiline=True, min_lines=2, max_lines=4)

        async def save(e):
            if not (title_i.value or "").strip() or not (address.value or "").strip():
                snack("İlan başlığı ve açık adres zorunludur.", ft.Colors.RED_700); return
            lat=lon=None
            try:
                geo=geocode(", ".join(x for x in [(address.value or "").strip(),
                                                    (district.value or "").strip(),"Türkiye"] if x))
                if geo: lat,lon=geo
            except Exception:
                pass
            with db() as c:
                cur=c.execute("""
                    INSERT INTO properties(title,listing_type,property_type,price,square_meter,
                    district,address,status,note,latitude,longitude,assigned_employee_id)
                    VALUES(?,?,?,?,?,?,?,'Aktif',?,?,?,?,?)
                """, (
                    title_i.value.strip(), listing.value or "Satılık", ptype.value or "Dükkan",
                    (price.value or "").strip(), (sqm.value or "").strip(),
                    (district.value or "").strip(), address.value.strip(),
                    (note.value or "").strip(), lat, lon,
                    int(emp.value) if emp.value else None
                ))
                c.commit(); pid=cur.lastrowid
            log_event(uid,uname,"employee","Dükkan oluşturuldu","Dükkan",pid,title_i.value.strip())
            reload(); page.pop_dialog(); await go("Dükkanlar"); snack("Dükkan eklendi.", ft.Colors.GREEN_700)

        page.show_dialog(ft.AlertDialog(
            modal=True, title=ft.Text("Yeni Dükkan"),
            content=ft.Container(
                content=ft.Column([title_i,listing,ptype,price,sqm,district,address,emp,note],
                                  tight=True,scroll=ft.ScrollMode.AUTO,spacing=10),
                width=500,height=560
            ),
            actions=[
                ft.TextButton(content=ft.Text("İptal"),on_click=lambda e:page.pop_dialog()),
                ft.Button(content=ft.Text("Kaydet"),on_click=save)
            ]
        ))

    def properties_page():
        async def add(e): property_form()
        controls=[ft.Row([
            ft.Text("Dükkanlar",size=20,weight=ft.FontWeight.BOLD),
            ft.Button(content=ft.Row([ft.Icon(ft.Icons.ADD_BUSINESS),ft.Text("Yeni Dükkan")],tight=True),on_click=add)
        ],alignment=ft.MainAxisAlignment.SPACE_BETWEEN)]
        for p in state["properties"]:
            controls.append(ft.Container(
                content=ft.Column([
                    ft.Row([ft.Text(p["title"],weight=ft.FontWeight.BOLD,expand=True),ft.Text(p["status"])]),
                    ft.Text(f"{p['listing_type']} • {p['property_type']}"),
                    ft.Text(f"Fiyat: {p.get('price') or '-'}"),
                    ft.Text(f"Adres: {p.get('address') or '-'}")
                ],spacing=6),
                bgcolor=ft.Colors.WHITE,padding=14,border_radius=12
            ))
        return controls

    def banner_form():
        prop=ft.TextField(label="Dükkan / İlan Adı")
        btype=ft.Dropdown(label="Branda Türü",value="Satılık",
                          options=[ft.DropdownOption(key=x,text=x) for x in ["Satılık","Kiralık","Yeni Proje","Kurumsal","Diğer"]])
        install=ft.TextField(label="Asılma Tarihi",hint_text="10.08.2026")
        remove=ft.TextField(label="Kaldırılma Tarihi")
        brandacilar=[e for e in state["employees"] if e.get("position")=="Brandacı"]
        responsible=ft.Dropdown(label="Sorumlu Brandacı",
                                options=[ft.DropdownOption(key=e["name"],text=e["name"]) for e in brandacilar])
        status=ft.Dropdown(label="Durum",value="Hazırlanıyor",
                           options=[ft.DropdownOption(key=x,text=x) for x in ["Asılı","Hazırlanıyor","Kaldırıldı","Hasarlı"]])
        location=ft.TextField(label="Branda Konumu")
        note=ft.TextField(label="Not",multiline=True,min_lines=2,max_lines=4)

        async def save(e):
            if not (prop.value or "").strip():
                snack("Dükkan / ilan adı zorunludur.",ft.Colors.RED_700);return
            with db() as c:
                cur=c.execute("""
                    INSERT INTO banners(property_name,banner_type,install_date,remove_date,
                    responsible_employee,status,location_note,photo_path,note)
                    VALUES(?,?,?,?,?,?,?,'',?)
                """,(
                    prop.value.strip(),btype.value or "Satılık",(install.value or "").strip(),
                    (remove.value or "").strip(),responsible.value or "",status.value or "Hazırlanıyor",
                    (location.value or "").strip(),(note.value or "").strip()
                ))
                c.commit();bid=cur.lastrowid
            log_event(uid,uname,"employee","Branda oluşturuldu","Branda",bid,prop.value.strip())
            reload();page.pop_dialog();await go("Brandalar");snack("Branda eklendi.",ft.Colors.GREEN_700)

        page.show_dialog(ft.AlertDialog(
            modal=True,title=ft.Text("Yeni Branda"),
            content=ft.Container(
                content=ft.Column([prop,btype,install,remove,responsible,status,location,note],
                                  tight=True,scroll=ft.ScrollMode.AUTO,spacing=10),
                width=500,height=520
            ),
            actions=[
                ft.TextButton(content=ft.Text("İptal"),on_click=lambda e:page.pop_dialog()),
                ft.Button(content=ft.Text("Kaydet"),on_click=save)
            ]
        ))

    def banners_page():
        async def add(e):banner_form()
        controls=[ft.Row([
            ft.Text("Brandalar",size=20,weight=ft.FontWeight.BOLD),
            ft.Button(content=ft.Row([ft.Icon(ft.Icons.ADD),ft.Text("Yeni Branda")],tight=True),on_click=add)
        ],alignment=ft.MainAxisAlignment.SPACE_BETWEEN)]
        for b in state["banners"]:
            controls.append(ft.Container(
                content=ft.Column([
                    ft.Row([ft.Text(b["property_name"],weight=ft.FontWeight.BOLD,expand=True),ft.Text(b["status"])]),
                    ft.Text(f"Tür: {b.get('banner_type') or '-'}"),
                    ft.Text(f"Sorumlu: {b.get('responsible_employee') or 'Atanmadı'}"),
                    ft.Text(f"Konum: {b.get('location_note') or '-'}")
                ],spacing=6),
                bgcolor=ft.Colors.WHITE,padding=14,border_radius=12
            ))
        return controls

    def documents_page():
        controls=[
            ft.Text("Dokümanlar",size=20,weight=ft.FontWeight.BOLD),
            ft.Container(
                content=ft.Row([
                    ft.Icon(ft.Icons.LOCK,color=ft.Colors.ORANGE_700),
                    ft.Text("Dosya açma ve indirme sekreter için kapalıdır.",expand=True)
                ]),
                bgcolor=ft.Colors.ORANGE_50,padding=12,border_radius=10
            )
        ]
        for d in state["documents"]:
            controls.append(ft.Container(
                content=ft.Column([
                    ft.Text(d["title"],weight=ft.FontWeight.BOLD),
                    ft.Text(d.get("document_type") or ""),
                    ft.Text(f"İlişkili: {d.get('related_to') or '-'}"),
                    ft.Text(d.get("note") or "Not yok",size=12,color=ft.Colors.GREY_600)
                ],spacing=5),
                bgcolor=ft.Colors.WHITE,padding=14,border_radius=12
            ))
        return controls

    def map_page():
        mapped=[p for p in state["properties"] if p.get("latitude") is not None and p.get("longitude") is not None]
        if ftm is None:
            return [ft.Container(
                content=ft.Column([
                    ft.Icon(ft.Icons.MAP,size=60,color=ft.Colors.ORANGE_700),
                    ft.Text("Harita paketi kurulu değil.",weight=ft.FontWeight.BOLD),
                    ft.Text("py -m pip install flet-map")
                ],horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                bgcolor=ft.Colors.WHITE,padding=30,border_radius=12
            )]
        if not mapped:
            return [ft.Container(
                content=ft.Text("Koordinatı bulunan dükkan yok. Yeni dükkan eklerken adres bulunabilirse haritaya otomatik düşer."),
                bgcolor=ft.Colors.WHITE,padding=25,border_radius=12
            )]
        markers=[]
        for p in mapped:
            async def click(e,item=p):
                page.show_dialog(ft.AlertDialog(
                    modal=True,title=ft.Text(item["title"]),
                    content=ft.Column([
                        ft.Text(f"{item['listing_type']} • {item['property_type']}"),
                        ft.Text(f"Bölge: {item.get('district') or '-'}"),
                        ft.Text(item.get("address") or "Adres yok")
                    ],tight=True),
                    actions=[ft.TextButton(content=ft.Text("Kapat"),on_click=lambda e:page.pop_dialog())]
                ))
            markers.append(ftm.Marker(
                coordinates=ftm.MapLatitudeLongitude(float(p["latitude"]),float(p["longitude"])),
                content=ft.IconButton(icon=ft.Icons.LOCATION_ON,icon_color=ft.Colors.RED_700,on_click=click)
            ))
        center_lat=sum(float(p["latitude"]) for p in mapped)/len(mapped)
        center_lon=sum(float(p["longitude"]) for p in mapped)/len(mapped)
        m=ftm.Map(
            initial_center=ftm.MapLatitudeLongitude(center_lat,center_lon),
            initial_zoom=11,
            interaction_configuration=ftm.InteractionConfiguration(flags=ftm.InteractionFlag.ALL),
            layers=[
                ftm.TileLayer(url_template="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                              user_agent_package_name="com.kalememlak.app"),
                ftm.MarkerLayer(markers=markers),
                ftm.SimpleAttribution(text="© OpenStreetMap contributors")
            ],
            expand=True
        )
        return [
            ft.Text("Dükkan Haritası",size=20,weight=ft.FontWeight.BOLD),
            ft.Container(content=m,height=600,border_radius=12,clip_behavior=ft.ClipBehavior.HARD_EDGE)
        ]

    builders={
        "Ana Sayfa":dashboard,
        "Müşteriler":customers_page,
        "Randevular":appointments_page,
        "Dükkanlar":properties_page,
        "Dükkan Haritası":map_page,
        "Brandalar":banners_page,
        "Dokümanlar":documents_page
    }

    async def go(name):
        title.value=name
        body.controls.clear()
        body.controls.extend(builders[name]())
        sidebar.visible=False
        page.update()

    def menu(name,icon):
        async def click(e):await go(name)
        return ft.ListTile(leading=ft.Icon(icon),title=ft.Text(name),on_click=click)

    async def open_side(e):
        sidebar.visible=True;page.update()
    async def close_side(e):
        sidebar.visible=False;page.update()

    sidebar=ft.Container(
        content=ft.Column([
            ft.Container(
                content=ft.Row([
                    ft.Image(src="kalem_logo_v2.png",width=85,height=55,fit="contain"),
                    ft.Column([ft.Text(uname,weight=ft.FontWeight.BOLD),ft.Text("Sekreter",color=ft.Colors.BLUE_700)],
                              expand=True,spacing=2),
                    ft.IconButton(icon=ft.Icons.CLOSE,on_click=close_side)
                ]),
                padding=16
            ),
            ft.Divider(height=1),
            menu("Ana Sayfa",ft.Icons.HOME),
            menu("Müşteriler",ft.Icons.GROUP),
            menu("Randevular",ft.Icons.CALENDAR_MONTH),
            menu("Dükkanlar",ft.Icons.STORE),
            menu("Dükkan Haritası",ft.Icons.MAP),
            menu("Brandalar",ft.Icons.FLAG),
            menu("Dokümanlar",ft.Icons.DESCRIPTION),
        ],spacing=0,scroll=ft.ScrollMode.AUTO),
        width=340,bgcolor=ft.Colors.WHITE,visible=False,
        shadow=ft.BoxShadow(blur_radius=18,color=ft.Colors.with_opacity(.18,ft.Colors.BLACK),offset=ft.Offset(4,0))
    )

    header=ft.Container(
        content=ft.Row([
            ft.IconButton(icon=ft.Icons.MENU,on_click=open_side),
            ft.Image(src="kalem_logo_v2.png",width=55,height=38,fit="contain"),
            title,ft.Container(expand=True),ft.Text(uname,weight=ft.FontWeight.BOLD)
        ]),
        bgcolor=ft.Colors.WHITE,padding=ft.Padding.symmetric(horizontal=14,vertical=10)
    )

    page.add(ft.Stack([
        ft.Column([header,ft.Container(content=body,padding=16,expand=True)],expand=True,spacing=0),
        sidebar
    ],expand=True))
    await go("Ana Sayfa")
