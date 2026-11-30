from AssemblyFunctions import *


def assembly_page(station_id='Assembly1'):
    st.title(f'{station_id} process', help='''
        \n **Note:** Ensure that each step is completed with precision for proper assembly.
        \n If you encounter any issues or have questions, talk with your teammates or call the instructor. ''')

    st.caption("")

    game_phase = fetch_order_info()
    handle_buttons(station_id, game_phase)
    display_images(station_id, game_phase)

    instruction_options = {
        "Complex1 cylinder": basic_cylinder_operations,
        "Complex2 cylinder": basic_cylinder2_operations,
        "Rod Clevis cylinder": RodClevis_operations,
        "Dual-fit cylinder": mixed_connectors_operations,
    }

    selected_instruction = st.selectbox(
        "Select the cylinder type to view the instructions",
        options=list(instruction_options.keys()),
        index=0,
        key=f'assembly_instruction_selector_{station_id}'
    )

    st.title("")

    instruction_options[selected_instruction]()
