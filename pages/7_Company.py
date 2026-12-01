"""
Page 7 · Company - the company's profile and depot (role B, Cosmo).

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.

Why there is no login: each company runs its own copy of the app with its
own electricity_prices.db, so nobody else sees its vans. The profile is
saved in the table settings (name, value), like the chosen tariff.
Since 1 Dec 2026 (added with Claude): the table of tariffs can be edited here. Later that day (changed
with Claude): shorter column names, so the whole table fits without scrolling sideways.
Redesigned with Claude on 1 Dec 2026 (Cosmo's design brief): the page header of design.py.
"""

import streamlit as st

from checks import check_tariffs
from daten import get_tariffs, save_setting, save_tariffs
from design import page_header
from ui_helpers import company, init_state

init_state()
profile = company()   # what is saved so far, e.g. profile["company_name"] ("" if empty)

page_header("Company", subtitle="Who uses the app and where the vans charge. "
                                "It is saved in electricity_prices.db, so it is still there next time.",
            eyebrow=profile["company_name"] or None)

# A message from the last click on Save (shown once, after the page reloads)
if "company_message" in st.session_state:
    st.success(st.session_state.pop("company_message"))

# st.form: the page only reacts when "Save changes" is pressed, not after
# every letter. All values come back at once.
with st.form("company"):
    # Each field starts with what is saved (value=...), so the user can change it.
    name = st.text_input("Company name", value=profile["company_name"], required=True,
                         placeholder="e.g. Muster Transport AG")
    address = st.text_input("Depot address", value=profile["depot_address"],
                            placeholder="e.g. Industriestrasse 1, 9000 St. Gallen")
    chargers = st.number_input("Chargers in the depot", min_value=1, max_value=200,
                               value=st.session_state.chargers,
                               help="The plan never charges more vehicles at the same time than there are chargers.")
    # Three fields side by side
    left, middle, right = st.columns(3)
    contact = left.text_input("Contact person", value=profile["contact_name"], placeholder="e.g. Anna Muster")
    # type="email" and type="phone" give the right keyboard on a phone and a
    # small icon; "email" also checks the format in the browser.
    email = middle.text_input("Email", value=profile["contact_email"], type="email",
                              placeholder="e.g. fleet@muster.ch")
    phone = right.text_input("Phone", value=profile["contact_phone"], type="phone",
                             placeholder="e.g. 071 123 45 67")
    saved = st.form_submit_button("Save changes", type="primary")  # True right after the click

if saved:
    # The browser already checks these, but a check in Python cannot be skipped.
    if name.strip() == "":
        st.error("Please enter the company name.")
    elif email.strip() != "" and "@" not in email:
        st.error(f"“{email}” is not an email address.")
    else:
        # Save every field in the table settings; .strip() removes spaces at the ends
        save_setting("company_name", name.strip())
        save_setting("depot_address", address.strip())
        save_setting("contact_name", contact.strip())
        save_setting("contact_email", email.strip())
        save_setting("contact_phone", phone.strip())
        save_setting("num_charging_stations", chargers)
        st.session_state.chargers = int(chargers)   # the Plan page reads it from here
        st.session_state.company_message = "Saved. The sidebar now shows your company."
        st.rerun()  # draw the page again, so the sidebar shows the new name

# --- Electricity tariffs (added on 1 Dec 2026, created with Claude) ------------------------
st.subheader("Electricity tariffs")
st.markdown("What your utility adds to the exchange price: grid fees, levies and its margin, in Rp./kWh. "
            "You find the numbers on your electricity bill or on the website of ElCom. A peak tariff costs "
            "more during the day, e.g. from 7:00 until 20:00. Change the examples or add your own tariff in "
            "the empty last row. The tariff box in the sidebar chooses which tariff the app uses.")

if "tariffs_version" not in st.session_state:
    st.session_state.tariffs_version = 0   # +1 after Save and Undo: the table starts again from the database
if "tariffs_message" in st.session_state:
    st.success(st.session_state.pop("tariffs_message"))


def undo_tariffs():
    """Button callback: forget the changes in the table of tariffs."""
    st.session_state.tariffs_version += 1


stored = get_tariffs()
# num_rows="dynamic": an empty row at the end adds a tariff, the checkbox in front of a row deletes it
edited = st.data_editor(
    stored, key=f"tariffs_editor_{st.session_state.tariffs_version}", num_rows="dynamic",
    hide_index=True, width="stretch",
    column_order=["name", "surcharge_rp_kwh", "peak_surcharge_rp_kwh", "peak_start", "peak_end"],
    # Short names and fixed widths (in pixels), so the five columns fit next to each other
    column_config={
        "name": st.column_config.TextColumn("Tariff", required=True, width=230),
        "surcharge_rp_kwh": st.column_config.NumberColumn("Surcharge", min_value=0, step=0.1, format="%g",
                                                          width=120, help="Rp./kWh on top of the exchange price."),
        "peak_surcharge_rp_kwh": st.column_config.NumberColumn(
            "Peak surcharge", min_value=0, step=0.1, format="%g", width=130,
            help="Rp./kWh during the peak hours. Leave the three peak columns empty if the price is the same "
                 "all day."),
        "peak_start": st.column_config.NumberColumn("Peak from", min_value=0, max_value=23, step=1, format="%d:00",
                                                    width=100),
        "peak_end": st.column_config.NumberColumn("Peak until", min_value=1, max_value=24, step=1, format="%d:00",
                                                  width=100, help="The peak tariff ends at this hour."),
    })
tariff_errors = check_tariffs(edited, st.session_state.tariff_id)
if tariff_errors:
    st.error("Please check the tariffs:\n\n- " + "\n- ".join(tariff_errors))
b1, b2, _ = st.columns([1, 1, 3])
if b1.button("Save tariffs", type="primary", disabled=bool(tariff_errors), width="stretch"):
    save_tariffs(edited)
    st.cache_data.clear()                  # the Savings page remembers its results per tariff
    st.session_state.tariffs_version += 1
    st.session_state.tariffs_message = f"Saved {len(edited)} tariffs. The sidebar and the plan use them now."
    st.rerun()                             # draw the sidebar again with the new names
b2.button("Undo", key="undo_tariffs", on_click=undo_tariffs, width="stretch")

st.subheader("Light or dark")
st.markdown("The app follows your computer, like the apps on a Mac or iPhone: light during "
            "the day, dark at night if your computer switches. To choose yourself, open the "
            "**⋮** menu at the top right and pick **Light** or **Dark**.")

with st.expander("Why is there no login?"):
    st.markdown("Each company runs its own copy of the app with its own database file, so "
                "nobody else can see its vans and nobody needs a password. A login would only "
                "be needed if many companies shared one app on the internet. Then every table "
                "would also need a column that says which company a row belongs to.")
