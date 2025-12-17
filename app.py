"""
app.py
Streamlit Gym Management System
- Admin portal
- Member portal (phone-only)
- FIX: Admin auto-repair if hash mismatch + show DB path
"""

from __future__ import annotations
from datetime import date, timedelta
import pandas as pd
import streamlit as st

import db
import auth
import utils
from models import PLAN_MONTHS

st.set_page_config(page_title="Gym Management System", layout="wide")


def init_once():
    # create/init db
    default_hash = auth.hash_password("admin123")
    db.init_db(default_hash)

    # ✅ Admin auto-repair (guarantee admin/admin123 works after fresh start)
    row = db.fetch_one("SELECT password_hash FROM admin_users WHERE username='admin'")
    if (not row) or (not auth.verify_password("admin123", row["password_hash"])):
        # replace admin record
        db.execute("DELETE FROM admin_users")
        from datetime import datetime
        now = datetime.utcnow().isoformat(timespec="seconds")
        db.execute(
            "INSERT INTO admin_users(username, password_hash, created_at) VALUES(?,?,?)",
            ("admin", default_hash, now),
        )
        db.force_password_change_on()


def ensure_session():
    st.session_state.setdefault("role", None)      # admin / member
    st.session_state.setdefault("username", None)
    st.session_state.setdefault("member_id", None)
    st.session_state.setdefault("page", "Dashboard")
    st.session_state.setdefault("edit_member_id", None)
    st.session_state.setdefault("payments_member_id", None)


def logout():
    st.session_state.role = None
    st.session_state.username = None
    st.session_state.member_id = None
    st.session_state.page = "Dashboard"
    st.success("Logged out.")
    st.rerun()


def refresh_member_statuses():
    rows = db.fetch_all("SELECT id, end_date FROM members")
    for r in rows:
        status = utils.infer_status(r["end_date"])
        db.execute("UPDATE members SET status=? WHERE id=?", (status, r["id"]))


def fetch_members(search: str = "", status_filter: str = "All", sort_end_date: bool = True):
    sql = "SELECT * FROM members WHERE 1=1"
    params = []
    if search.strip():
        sql += " AND (full_name LIKE ? OR phone LIKE ?)"
        like = f"%{search.strip()}%"
        params.extend([like, like])
    if status_filter in ("active", "expired"):
        sql += " AND status=?"
        params.append(status_filter)
    sql += " ORDER BY end_date ASC" if sort_end_date else " ORDER BY id DESC"
    return db.fetch_all(sql, tuple(params))


# -------------------- Login --------------------

def login_screen():
    st.title("🔐 Gym System Login")

    # ✅ show the actual db path so you delete the right file
    st.caption(f"DB Path: {db.db_path_str()}")

    tab1, tab2 = st.tabs(["Owner Login", "Member Login"])

    with tab1:
        st.subheader("Owner/Admin")
        username = st.text_input("Username", value="admin", key="a_user")
        password = st.text_input("Password", type="password", key="a_pass")
        if st.button("Login (Admin)", type="primary", key="a_login"):
            if auth.admin_login(username.strip(), password):
                st.session_state.role = "admin"
                st.session_state.username = username.strip()
                st.rerun()
            else:
                st.error("Invalid username or password.")

        st.info("Default (fresh DB): admin / admin123 ثم هيجبرك تغيّر الباسورد.")

    with tab2:
        st.subheader("Member/Client")
        phone = st.text_input("Phone number", key="m_phone")
        if st.button("Login (Phone Only)", type="primary", key="m_login_phone"):
            mid = auth.member_login_by_phone_only(phone.strip())
            if mid:
                st.session_state.role = "member"
                st.session_state.member_id = mid
                st.rerun()
            else:
                st.error("Login failed (access disabled OR mode is PIN).")


def force_change_password_screen():
    st.title("⚠️ Change Admin Password (Required)")
    st.warning("لازم تغيّر الباسورد الافتراضي قبل استخدام النظام.")

    new1 = st.text_input("New password", type="password")
    new2 = st.text_input("Confirm new password", type="password")

    if st.button("Update password", type="primary"):
        if len(new1) < 6:
            st.error("Password must be at least 6 characters.")
            return
        if new1 != new2:
            st.error("Passwords do not match.")
            return
        auth.change_admin_password(st.session_state.username, new1)
        st.success("Password updated.")
        st.rerun()


# -------------------- Admin Pages --------------------

def dashboard_page():
    st.header("📊 Dashboard")
    refresh_member_statuses()

    total_active = db.fetch_one("SELECT COUNT(*) AS c FROM members WHERE status='active'")["c"]
    today = date.today()
    in_7 = (today + timedelta(days=7)).isoformat()

    expiring_soon = db.fetch_one(
        "SELECT COUNT(*) AS c FROM members WHERE status='active' AND end_date BETWEEN ? AND ?",
        (today.isoformat(), in_7),
    )["c"]

    month_start = today.replace(day=1).isoformat()
    month_end = (today.replace(day=28) + timedelta(days=4)).replace(day=1).isoformat()
    monthly_rev = db.fetch_one(
        "SELECT COALESCE(SUM(amount),0) AS s FROM payments WHERE date>=? AND date<?",
        (month_start, month_end),
    )["s"]

    c1, c2, c3 = st.columns(3)
    c1.metric("Total active members", int(total_active))
    c2.metric("Expiring in next 7 days", int(expiring_soon))
    c3.metric("Monthly revenue (current month)", f"{float(monthly_rev):.2f}")

    st.divider()
    st.subheader("Expiring soon (next 7 days)")
    rows = db.fetch_all(
        """
        SELECT id, full_name, phone, end_date
        FROM members
        WHERE status='active' AND end_date BETWEEN ? AND ?
        ORDER BY end_date ASC
        """,
        (today.isoformat(), in_7),
    )
    st.dataframe(pd.DataFrame([dict(r) for r in rows]), use_container_width=True, hide_index=True) if rows else st.caption("No members expiring soon.")


def member_form(existing=None):
    if existing:
        st.subheader(f"✏️ Edit Member (ID: {existing['id']})")
    else:
        st.subheader("➕ Add Member")

    col1, col2, col3 = st.columns(3)
    with col1:
        full_name = st.text_input("Full name", value=(existing["full_name"] if existing else ""))
        phone = st.text_input("Phone", value=(existing["phone"] if existing else ""))
        national_id = st.text_input("National ID (optional)", value=(existing["national_id"] if existing else ""))

    with col2:
        join_date = st.date_input("Join date", value=(utils.parse_iso(existing["join_date"]) if existing else date.today())).isoformat()
        plan_type = st.selectbox("Plan type", options=list(PLAN_MONTHS.keys()),
                                 index=(list(PLAN_MONTHS.keys()).index(existing["plan_type"]) if existing else 0))
        plan_price = st.text_input("Plan price", value=(str(existing["plan_price"]) if existing else "300"))

    with col3:
        start_date = st.date_input("Start date", value=(utils.parse_iso(existing["start_date"]) if existing else date.today())).isoformat()
        auto_end = utils.calc_end_date(start_date, plan_type)
        end_date = st.date_input("End date (auto, editable)",
                                 value=(utils.parse_iso(existing["end_date"]) if existing else utils.parse_iso(auto_end))).isoformat()
        status = st.selectbox("Status", ["active", "expired"], index=(0 if (existing and existing["status"] == "active") or (not existing) else 1))

    errors = utils.validate_member_inputs(full_name, phone, plan_price, start_date, end_date)
    for e in errors:
        st.error(e)

    if st.button("Save", type="primary", disabled=bool(errors)):
        nat = national_id.strip() or None
        price = float(plan_price)

        if existing:
            db.execute(
                """
                UPDATE members SET full_name=?, phone=?, national_id=?, join_date=?,
                    plan_type=?, plan_price=?, start_date=?, end_date=?, status=?
                WHERE id=?
                """,
                (full_name.strip(), phone.strip(), nat, join_date, plan_type, price, start_date, end_date, status, existing["id"]),
            )
            # sync member_users phone if exists
            db.execute("UPDATE member_users SET phone=? WHERE member_id=?", (phone.strip(), existing["id"]))
            st.success("Member updated.")
        else:
            mid = db.execute(
                """
                INSERT INTO members(full_name, phone, national_id, join_date, plan_type, plan_price, start_date, end_date, status)
                VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (full_name.strip(), phone.strip(), nat, join_date, plan_type, price, start_date, end_date, status),
            )
            auth.ensure_member_user(mid, phone.strip())
            # disabled by default
            db.execute("UPDATE member_users SET is_active=0 WHERE member_id=?", (mid,))
            st.success("Member added (member access created but DISABLED). Enable from access panel.")
        st.rerun()


def member_access_panel(member_row):
    st.subheader("🔑 Member Access (Client Login)")
    mid = int(member_row["id"])
    phone = member_row["phone"]

    mu = db.fetch_one("SELECT * FROM member_users WHERE member_id=?", (mid,))
    if not mu:
        auth.ensure_member_user(mid, phone)
        mu = db.fetch_one("SELECT * FROM member_users WHERE member_id=?", (mid,))

    enabled = st.toggle("Enable member login", value=bool(mu["is_active"]))
    mode = st.radio("Auth mode", ["phone_only", "pin"], index=0 if mu["auth_mode"] == "phone_only" else 1)

    c1, c2 = st.columns(2)
    with c1:
        if st.button("Save access"):
            auth.set_member_access(mid, phone, enabled)
            auth.set_member_auth_mode(mid, mode)
            st.success("Updated.")
            st.rerun()

    with c2:
        st.write("Reset PIN (optional)")
        pin = st.text_input("New PIN", type="password")
        if st.button("Reset PIN"):
            if len(pin.strip()) < 4:
                st.error("PIN must be at least 4 chars.")
            else:
                auth.reset_member_pin(mid, pin.strip())
                st.success("PIN set (mode forced to PIN).")
                st.rerun()


def members_page():
    st.header("👥 Members")
    refresh_member_statuses()

    with st.sidebar:
        st.subheader("Search & Filters")
        search = st.text_input("Search (name/phone)")
        status_filter = st.selectbox("Status", ["All", "active", "expired"])
        sort_end = st.checkbox("Sort by end_date", value=True)

    rows = fetch_members(search=search, status_filter=status_filter, sort_end_date=sort_end)
    df = pd.DataFrame([dict(r) for r in rows]) if rows else pd.DataFrame(columns=[
        "id","full_name","phone","national_id","join_date","plan_type","plan_price","start_date","end_date","status"
    ])
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.divider()
    colA, colB = st.columns([1, 2])
    with colA:
        st.subheader("Select member")
        ids = df["id"].tolist() if not df.empty else []
        selected = st.selectbox("Member ID", ["(none)"] + [str(i) for i in ids])

    with colB:
        if selected != "(none)":
            m = db.fetch_one("SELECT * FROM members WHERE id=?", (int(selected),))
            c1, c2, c3 = st.columns(3)
            with c1:
                if st.button("Edit"):
                    st.session_state.edit_member_id = int(selected)
                    st.rerun()
            with c2:
                if st.button("View payments"):
                    st.session_state.payments_member_id = int(selected)
                    st.session_state.page = "Payments"
                    st.rerun()
            with c3:
                confirm = st.checkbox("Confirm delete", value=False)
                if st.button("Delete", disabled=not confirm):
                    db.execute("DELETE FROM members WHERE id=?", (int(selected),))
                    st.success("Deleted.")
                    st.rerun()

            st.divider()
            member_access_panel(m)

    st.divider()
    if st.session_state.get("edit_member_id"):
        existing = db.fetch_one("SELECT * FROM members WHERE id=?", (st.session_state.edit_member_id,))
        if existing:
            member_form(existing=existing)
        if st.button("Cancel edit"):
            st.session_state.edit_member_id = None
            st.rerun()
    else:
        member_form(existing=None)


def payments_page():
    st.header("💳 Payments")
    refresh_member_statuses()

    members = db.fetch_all("SELECT id, full_name, phone FROM members ORDER BY full_name ASC")
    if not members:
        st.info("No members yet.")
        return

    default_mid = st.session_state.get("payments_member_id", members[0]["id"])
    options = {f"{m['full_name']} ({m['phone']}) - ID {m['id']}": m["id"] for m in members}
    labels = list(options.keys())
    idx = next((i for i, lab in enumerate(labels) if options[lab] == default_mid), 0)

    chosen = st.selectbox("Member", labels, index=idx)
    member_id = options[chosen]
    st.session_state.payments_member_id = member_id

    st.subheader("Add payment")
    c1, c2, c3, c4 = st.columns([1, 1, 1, 2])
    with c1:
        amount = st.text_input("Amount", value="300")
    with c2:
        pay_date = st.date_input("Date", value=date.today()).isoformat()
    with c3:
        method = st.selectbox("Method", ["cash", "card", "transfer"])
    with c4:
        notes = st.text_input("Notes", value="")

    if st.button("Record payment", type="primary"):
        try:
            amt = float(amount)
            if amt <= 0:
                st.error("Amount must be > 0.")
            else:
                db.execute(
                    "INSERT INTO payments(member_id, amount, date, method, notes) VALUES(?,?,?,?,?)",
                    (member_id, amt, pay_date, method, notes.strip() or None),
                )
                st.success("Payment recorded.")
                st.rerun()
        except Exception:
            st.error("Amount must be numeric.")

    st.divider()
    st.subheader("Payment history")
    rows = db.fetch_all(
        "SELECT id, member_id, amount, date, method, notes FROM payments WHERE member_id=? ORDER BY date DESC, id DESC",
        (member_id,),
    )
    st.dataframe(pd.DataFrame([dict(r) for r in rows]), use_container_width=True, hide_index=True) if rows else st.caption("No payments.")


def renewals_page():
    st.header("🔁 Renewals")
    refresh_member_statuses()

    members = db.fetch_all("SELECT id, full_name, phone, plan_type, plan_price, end_date FROM members ORDER BY full_name ASC")
    if not members:
        st.info("No members yet.")
        return

    options = {f"{m['full_name']} ({m['phone']}) - ID {m['id']}": m["id"] for m in members}
    chosen = st.selectbox("Member", list(options.keys()))
    member_id = options[chosen]
    m = db.fetch_one("SELECT * FROM members WHERE id=?", (member_id,))

    col1, col2, col3 = st.columns(3)
    with col1:
        plan_type = st.selectbox("New plan type", options=list(PLAN_MONTHS.keys()),
                                 index=list(PLAN_MONTHS.keys()).index(m["plan_type"]))
    with col2:
        plan_price = st.text_input("New plan price", value=str(m["plan_price"]))
    with col3:
        current_end = utils.parse_iso(m["end_date"])
        default_start = date.today() if current_end < date.today() else (current_end + timedelta(days=1))
        start_date = st.date_input("Start date", value=default_start).isoformat()

    end_date = utils.calc_end_date(start_date, plan_type)
    st.info(f"Auto end date: **{end_date}**")

    record_payment = st.toggle("Record payment now", value=True)
    pay_method = st.selectbox("Payment method", ["cash", "card", "transfer"], disabled=not record_payment)
    pay_notes = st.text_input("Payment notes", value="", disabled=not record_payment)

    if st.button("Renew", type="primary"):
        errs = utils.validate_member_inputs(m["full_name"], m["phone"], plan_price, start_date, end_date)
        if errs:
            for e in errs:
                st.error(e)
            return

        price = float(plan_price)
        status = utils.infer_status(end_date)
        db.execute("UPDATE members SET plan_type=?, plan_price=?, start_date=?, end_date=?, status=? WHERE id=?",
                   (plan_type, price, start_date, end_date, status, member_id))

        if record_payment:
            db.execute("INSERT INTO payments(member_id, amount, date, method, notes) VALUES(?,?,?,?,?)",
                       (member_id, price, date.today().isoformat(), pay_method, pay_notes.strip() or None))

        st.success("Renewed.")
        st.rerun()


def reports_page():
    st.header("🧾 Reports")
    refresh_member_statuses()

    members = db.fetch_all("SELECT * FROM members ORDER BY id DESC")
    if members:
        st.download_button("Download members.csv", data=utils.members_to_csv_bytes(members),
                           file_name="members.csv", mime="text/csv")

    payments = db.fetch_all(
        """
        SELECT p.id, p.member_id, m.full_name, p.amount, p.date, p.method, p.notes
        FROM payments p
        JOIN members m ON m.id = p.member_id
        ORDER BY p.date DESC, p.id DESC
        """
    )
    if payments:
        st.download_button("Download payments.csv", data=utils.payments_to_csv_bytes(payments),
                           file_name="payments.csv", mime="text/csv")

    st.subheader("Revenue summary by month")
    st.dataframe(utils.revenue_summary_by_month(), use_container_width=True, hide_index=True)


def reminders_page():
    st.header("⏰ Expiring Soon (Next 7 days)")
    refresh_member_statuses()
    today = date.today()
    in_7 = (today + timedelta(days=7)).isoformat()
    rows = db.fetch_all(
        "SELECT id, full_name, phone, end_date FROM members WHERE status='active' AND end_date BETWEEN ? AND ? ORDER BY end_date ASC",
        (today.isoformat(), in_7),
    )
    st.dataframe(pd.DataFrame([dict(r) for r in rows]), use_container_width=True, hide_index=True) if rows else st.caption("No expiring-soon members.")


def settings_page():
    st.header("⚙️ Settings")

    st.subheader("Change admin password")
    p1 = st.text_input("New password", type="password")
    p2 = st.text_input("Confirm new password", type="password")
    if st.button("Update password", type="primary"):
        if len(p1) < 6:
            st.error("Password must be at least 6 characters.")
        elif p1 != p2:
            st.error("Passwords do not match.")
        else:
            auth.change_admin_password(st.session_state.username, p1)
            st.success("Password updated.")

    st.divider()
    st.subheader("Sample data")
    if st.button("Insert sample data"):
        utils.insert_sample_data()
        st.success("Inserted.")
        st.rerun()


def admin_app():
    st.sidebar.title("🏋️ Admin Panel")
    st.sidebar.caption(f"Logged in as: {st.session_state.username}")

    pages = ["Dashboard", "Members", "Payments", "Renewals", "Reports", "Reminders", "Settings"]
    st.session_state.page = st.sidebar.radio("Navigate", pages, index=pages.index(st.session_state.page))

    if st.sidebar.button("Logout"):
        logout()
        return

    if st.session_state.page == "Dashboard":
        dashboard_page()
    elif st.session_state.page == "Members":
        members_page()
    elif st.session_state.page == "Payments":
        payments_page()
    elif st.session_state.page == "Renewals":
        renewals_page()
    elif st.session_state.page == "Reports":
        reports_page()
    elif st.session_state.page == "Reminders":
        reminders_page()
    elif st.session_state.page == "Settings":
        settings_page()


# -------------------- Member Portal --------------------

def member_portal():
    refresh_member_statuses()
    mid = int(st.session_state.member_id)
    m = db.fetch_one("SELECT * FROM members WHERE id=?", (mid,))
    if not m:
        st.error("Member not found.")
        return

    st.sidebar.title("👤 Member Portal")
    st.sidebar.caption(m["full_name"])
    page = st.sidebar.radio("Menu", ["My Dashboard", "My Payments", "Logout"], index=0)

    if page == "Logout":
        logout()
        return

    if page == "My Dashboard":
        st.title(f"Welcome, {m['full_name']} 👋")
        st.metric("Status", m["status"])
        st.write("Start date:", m["start_date"])
        st.write("End date:", m["end_date"])
        days_left = (utils.parse_iso(m["end_date"]) - date.today()).days
        st.info(f"Remaining days: {days_left}" if days_left >= 0 else f"Expired منذ {-days_left} يوم")

    if page == "My Payments":
        rows = db.fetch_all("SELECT id, amount, date, method, notes FROM payments WHERE member_id=? ORDER BY date DESC, id DESC", (mid,))
        st.dataframe(pd.DataFrame([dict(r) for r in rows]), use_container_width=True, hide_index=True) if rows else st.caption("No payments.")


def run():
    init_once()
    ensure_session()

    if st.session_state.role is None:
        login_screen()
        return

    if st.session_state.role == "admin":
        if db.is_force_password_change():
            force_change_password_screen()
            return
        admin_app()
        return

    if st.session_state.role == "member":
        member_portal()
        return


if __name__ == "__main__":
    run()
