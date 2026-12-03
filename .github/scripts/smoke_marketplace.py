from pathlib import Path
import sys
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageGrab

from vkus import cloud_marketplace


from types import SimpleNamespace


class SmokeMarketplaceClient:
    is_authenticated = False
    session = None
    session_persistence_available = False

    def list_listings(self, **_kwargs):
        return [
            {
                "id": "smoke-1", "owner_id": "other-user", "kind": "Ищу",
                "category": "Услуги", "title": "Нужен мастер по ремонту ноутбука",
                "description": "Ищу специалиста для диагностики и ремонта ноутбука. Желательно сегодня.",
                "city": "Оренбург", "price": "5000", "currency": "RUB",
                "status": "Активно", "created_at": "2026-12-03T12:00:00",
                "contact": "demo-vkus"
            },
            {
                "id": "smoke-2", "owner_id": "another-user", "kind": "Предлагаю",
                "category": "Услуги", "title": "Ремонт компьютеров и ноутбуков",
                "description": "Диагностика, настройка Windows, замена комплектующих и обслуживание ПК.",
                "city": "Орск", "price": "от 1000", "currency": "RUB",
                "status": "Активно", "created_at": "2026-12-02T10:30:00",
                "contact": "@demo_vkus"
            },
        ]


cloud_marketplace.SupabaseMarketplaceClient = SmokeMarketplaceClient

from vkus.app import VkusApp

app = VkusApp()
app._unlock()
app._show_marketplace()
app.root.update_idletasks()
app.root.update()

# Verify that the asynchronous cloud-listing request returns control to Tk and
# that its visible loading state reaches a completed result.
market_status = app.marketplace_page._marketplace_load_status
market_progress = app.marketplace_page._marketplace_load_progress
assert market_status.winfo_exists() and market_progress.winfo_exists()
deadline = time.monotonic() + 4
while time.monotonic() < deadline:
    app.root.update()
    if market_status.cget("text").startswith("Найдено объявлений:"):
        break
    time.sleep(0.01)
assert market_status.cget("text").startswith("Найдено объявлений:"), "Marketplace background load did not complete or update its status"

out = Path("artifacts")
out.mkdir(exist_ok=True)
ImageGrab.grab().save(out / "vkus-marketplace-role-gate.png")

canvas = app.marketplace_page._marketplace_gate_canvas
canvas.update_idletasks()
gate = canvas.master
source = Image.open(
    ROOT / "vkus" / "assets" / "marketplace_role_gate.png"
)
cw, ch = canvas.winfo_width(), canvas.winfo_height()
scale = min(cw / source.width, ch / source.height)
ox = (cw - source.width * scale) / 2
oy = (ch - source.height * scale) / 2
hit_x = round(((276 + 772) / 2) * scale + ox)
hit_y = round(((617 + 709) / 2) * scale + oy)
canvas.event_generate("<Button-1>", x=hit_x, y=hit_y)
app.root.update_idletasks()
app.root.update()

forms = [child for child in gate.winfo_children()
         if child is not canvas and child.winfo_exists()]
assert forms, "Role image hotspot did not open the registration form"
ImageGrab.grab().save(out / "vkus-marketplace-registration-form.png")

# Exercise the real listing-card layout with a deterministic in-memory account.
# This is a UI fixture only; it does not connect to or seed the live Supabase project.
market = app.marketplace_page
client = market._marketplace_client
client.is_authenticated = True
client.session = SimpleNamespace(user={
    "id": "smoke-user",
    "email": "demo@vkus.local",
    "user_metadata": {"marketplace_role": "Рекламодатель"},
})
market._marketplace_gate.place_forget()
market._marketplace_refresh()
deadline = time.monotonic() + 4
while time.monotonic() < deadline:
    app.root.update()
    if market._marketplace_load_status.cget("text").startswith("Найдено объявлений: 2"):
        break
    time.sleep(0.01)
assert market._marketplace_load_status.cget("text").startswith("Найдено объявлений: 2"), "Marketplace listing cards did not render"
assert len(market._marketplace_cards_frame.winfo_children()) == 2, "Expected two listing cards"
card_text = [
    child.cget("text")
    for card in market._marketplace_cards_frame.winfo_children()
    for child in card.winfo_children()
    if isinstance(child, tk.Label)
]
assert any("Нужен мастер по ремонту ноутбука" in value for value in card_text)
assert any("Ремонт компьютеров и ноутбуков" in value for value in card_text)
ImageGrab.grab().save(out / "vkus-marketplace-listings.png")

app.close()
print("Marketplace role gate and registration hotspot smoke test passed.")
