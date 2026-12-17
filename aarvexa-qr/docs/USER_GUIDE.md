# Admin & Staff Usage Guide

## Naya restaurant setup — /setup
Owner khud setup karta hai: restaurant name/details → owner account → tables
(count ya names) → pura menu paste (`Category | Item | Price | veg`, ek line = ek item).
QR codes auto ban jaate hain. Baad me Admin se sab customize hota rehta hai:
bulk tables, menu import/replace, item/price edit, staff accounts.

## Admin (owner) — /admin
- **Restaurant settings:** name, description, address, phone, logo URL, tax %.
- **Tables & QR:** add tables, download/print QR per table, disable a table, or regenerate
  its token (old printed QR stops working — reprint after regenerating).
- **Categories / Menu items:** add, edit, remove; set price, veg/non-veg, availability,
  customizations (comma-separated), image URL or upload (JPG/PNG/WebP ≤5 MB).
  Changes appear on customer phones immediately.
- **Staff accounts:** create reception/kitchen/admin users, disable accounts.

## Reception — /reception
- Stats for today + live order board (new orders pop in automatically, with a sound-free toast).
- Accept → Forward to Kitchen (whole order or **Forward selected…** for partial forwarding).
- Add items to an open order, cancel with a reason (required), complete ready orders.
- Filter by status; previous orders stay in history — nothing is overwritten.
- If the red connection banner appears, orders still save; tap Refresh — live sync resumes automatically.

## Kitchen — /kitchen
- Only forwarded items appear, with table, quantity, customization and notes.
- Mark each item **Preparing**, then **Ready**. Reception + customer see updates live.
- Kitchen accounts cannot open admin or change prices (enforced on the server).

## Customer — scan table QR
- Menu opens in the browser, table number shown, no login/app.
- Search, veg filter, categories, customization + notes, cart, place order,
  order number confirmation, live status tracking. Scan again to order more.
