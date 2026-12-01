from ProductionPlanningPage import *
from QualityPage import *
from ExpeditionPage import *
from QualityExpeditionPage import *
from SupervisorPage import *
from Assembly1Page import *
from Assembly2Page import *
from SignUp import *
from LogisticsPage import *
from QualityControlFunctions import get_game_phase
from AssemblyFlowFunctions import STATION_NAMES
from ProductionTrajectoryPage import production_trajectory_page

import time

from streamlit_option_menu import option_menu
from streamlit_authenticator import Authenticate
from streamlit_autorefresh import st_autorefresh
from SupervisorFunctions import update_timer

if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False


def unique_key(page_name):
    return f"{page_name}_{int(time.time())}"


def website():
    users = fetch_users()
    usernames = [user['username'] for user in users]

    credentials = {'usernames': {}}

    for user in users:
        credentials['usernames'][user['username']] = {'name': user['email'], 'password': user['hashed_password']}

    if not st.session_state.logged_in:
        c1, c2, c3 = st.columns(3)
        with c2:
            st.image('images/UC_logo.png')

        st.write(
            "<div style='text-align: center;'>"
            "<strong style='color: #003366;'>Welcome to the UC Factory Lab Optimizer!</strong><br><br>"
            "</div>"
            "<div style='text-align: left;'>"
            "This app enhances your experience within the UC Factory Lab, where hands-on learning meets cutting-edge "
            "industrial technology. By streamlining production tasks, our app allows you to efficiently interact with "
            "the assembly line, working seamlessly with robots and advanced systems to perform assembly and other "
            "tasks. Leverage the principles of Lean Manufacturing and Continuous Improvement as you engage in "
            "real-world production scenarios. Enjoy a smarter, more efficient assembly process with the UC Factory "
            "Lab Optimizer.<br><br>"
            "</div>",
            unsafe_allow_html=True)

        organization = st.text_input(f":blue[**Insert your organization**]", key='org')
        key = unique_key('login')
        st_autorefresh(limit=100, interval=10000, key='key')

    authenticator = Authenticate(credentials, cookie_name='Streamlit', cookie_key='key', cookie_expiry_days=4)

    email, authentication_status, username = authenticator.login()

    if username:
        if username in usernames:
            if authentication_status:
                st.session_state.logged_in = True
                session_key = str(get_key(username))
                permission = []
                st_autorefresh(limit=50, interval=10000, key='login')

                if session_key == 'Supervisor':
                    permission = ["Supervisor", "Production planning", "Logistics operator",
                                  'Assembly1', 'Assembly2', "Quality control", "Expedition", "Production trajectory"]

                    # Keep the game timer visible and running on all supervisor-accessible pages.
                    update_timer()

                if session_key == 'Production planning':
                    permission = ["Production planning"]

                if session_key == 'Assembly process':
                    permission = ["Assembly1", "Assembly2"]

                if session_key == 'Logistics operator':
                    permission = ["Logistics operator"]

                if session_key == 'Quality control':
                    permission = ["Quality control"]

                if session_key == 'Expedition':
                    permission = ["Expedition"]

                with st.sidebar:
                    st.image('images/UC_logo_horizontal.png', use_column_width=True)

                    icon_map = {
                        "Supervisor": "bar-chart",
                        "Production planning": "envelope",
                        "Logistics operator": "screwdriver",
                        "Assembly1": "tools",
                        "Assembly2": "tools",
                        "Quality control": "journal-check",
                        "Expedition": "box-arrow-up-right",
                        "Production trajectory": "graph-up"
                    }

                    # In every round the Assembly1/Assembly2 entries are shown as WS1/WS2.
                    menu_options = [STATION_NAMES.get(option, option) for option in permission]

                    selected_label = option_menu(
                        menu_title="Main Menu",
                        options=menu_options,
                        icons=[icon_map.get(option, "circle") for option in permission],
                        menu_icon="house",
                        default_index=0)
                    selected = permission[menu_options.index(selected_label)] \
                        if selected_label in menu_options else selected_label

                    authenticator.logout('Log Out', 'sidebar')

                if selected == "Supervisor":
                    key = unique_key('supervisor')
                    st_autorefresh(limit=600, interval=6000, key='supervisor')
                    supervisor_page()

                if selected == "Production planning":
                    st_autorefresh(limit=600, interval=10000, key='assembly')
                    production_page()

                if selected == "Assembly1":
                    st_autorefresh(limit=600, interval=10000, key='assembly1')
                    assembly1_page()

                if selected == "Assembly2":
                    st_autorefresh(limit=600, interval=10000, key='assembly2')
                    assembly2_page()

                if selected == "Production trajectory":
                    st_autorefresh(limit=600, interval=10000, key='trajectory')
                    production_trajectory_page()

                if selected == "Logistics operator":
                    st_autorefresh(limit=600, interval=10000, key='logistics')
                    logistics_page()

                if selected == 'Quality control':
                    key = unique_key('quality')
                    st_autorefresh(limit=600, interval=10000, key='quality')
                    game_phase = get_game_phase()
                    if game_phase == "Game 2":
                        quality_expedition_page()
                    else:
                        quality_page()

                if selected == 'Expedition':
                    key = unique_key('expedition')
                    st_autorefresh(limit=600, interval=10000, key='expedition')
                    game_phase = get_game_phase()
                    if game_phase == "Game 2":
                        # For Game 2, redirect to combined Quality & Expedition page
                        st.info("📌 In Game 2, Quality Control and Expedition are combined. Please select 'Quality control' to access both functions.")
                    else:
                        expedition_page()

               
    if not authentication_status:
        st.session_state.logged_in = False

        st_autorefresh(limit=2, key='email_link')
        email = "samuel.moniz@dem.uc.pt"
        subject = "Support"
        body = "Please explain your doubt and we will answer as soon as possible. Thank you!"

        mailto_url = f"mailto:{email}?subject={subject}&body={body}"

        st.markdown(f"[Send an Email](<{mailto_url}>)", unsafe_allow_html=True)

    c = st.container()
    if authentication_status is False and username is None:
        with c:
            st.error('Invalid username or password. Please check your credentials and try again.')


if __name__ == '__main__':
    website()
