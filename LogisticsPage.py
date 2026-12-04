from LogisticsFunctions import *
from AssemblyFlowFunctions import ROUND1, pickup_section, get_phase


def logistics_page():
    st.title('Logistics', help='''\n Please pick the listed materials and quantities for the order and deliver them 
    to the designated workstations. Ensure accuracy and timeliness in your task. ''')

    if get_phase() == ROUND1:
        # Round 1: logistics also carries the boxes between stations; ready boxes are shown automatically.
        pickup_section()

    game_phase, id_game1, id_game2 = fetch_order_info()
    handle_buttons(game_phase, id_game1, id_game2)
    display_images(game_phase)
