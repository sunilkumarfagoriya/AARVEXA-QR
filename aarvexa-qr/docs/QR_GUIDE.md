# QR Generation & Printing Guide
1. Set `PUBLIC_BASE_URL` to your final public HTTPS domain **before** printing.
2. Admin → Tables & QR codes → **Add table + QR** for each table (T1, T2, …).
3. **Download QR** (PNG) per table, or **Print QR sheet** for all tables at once.
4. Print on table tents/stands; add your restaurant name + "Scan to order" text in your print design.
5. Test each printed QR with a phone camera: correct table number must show on the menu.
- Each QR contains a random 256-bit token — table numbers cannot be guessed or edited in the URL.
- Menu/price changes never break printed QRs. Only **New token** or **Disable** invalidates one
  (use if a QR is copied to another location or a table is removed).
