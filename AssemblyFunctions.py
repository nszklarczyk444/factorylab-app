import streamlit as st
import pandas as pd
from pymongo import MongoClient
from streamlit_autorefresh import st_autorefresh

client = MongoClient("mongodb://localhost:27017/")
db = client['local']
collection3 = db['qualityOrders']
collection18 = db['GamePhaseConfig']
collection21 = db['AssemblyOrders']
collection22 = db['AssemblyOrdersProcess']

def _station_key(station_id, key):
    return f"assembly_{station_id}_{key}"


def _ensure_station_state(station_id):
    current_order_key = _station_key(station_id, "current_order")
    current_label_key = _station_key(station_id, "current_label")

    if current_order_key not in st.session_state:
        st.session_state[current_order_key] = None
    if current_label_key not in st.session_state:
        st.session_state[current_label_key] = ""


def basic_cylinder_operations():
    tab_data = [
        {'Operation': 'A', 'Description': 'Position the cylinder barrel in the vertical in a flat surface'},
        {'Operation': 'B', 'Description': 'Connect the back section and the cylinder barrel'},
        {'Operation': 'C', 'Description': 'Insert screw number one'},
        {'Operation': 'D', 'Description': 'Insert screw number two'},
        {'Operation': 'E', 'Description': 'Place the piston in the barrel hole and push it to connect it to the back '
                                          'section of the cylinder'},
        {'Operation': 'F', 'Description': 'Insert the top section in the piston rod and connect it to the barrel'},
        {'Operation': 'G', 'Description': 'Insert screw number three'},
        {'Operation': 'H', 'Description': 'Insert screw number four'},
        {'Operation': 'I', 'Description': 'Screw in the nut in the piston rod'},
        {'Operation': 'J', 'Description': 'Insert the swivel flange and connect it to the section.'},
        {'Operation': 'K', 'Description': 'Insert the connector push-in fitting'},
        {'Operation': 'L', 'Description': 'Insert the connector push-in L-fitting'}
    ]
    

    df = pd.DataFrame(tab_data)
    st.image('images/Complex_assembly.png')
    st.dataframe(df, hide_index=True, use_container_width=True)


def basic_cylinder2_operations():
    tab_data = [
        {'Operation': 'A', 'Description': 'Position the cylinder barrel in the vertical in a flat surface'},
        {'Operation': 'B', 'Description': 'Connect the back section and the cylinder barrel'},
        {'Operation': 'C', 'Description': 'Insert screw number one'},
        {'Operation': 'D', 'Description': 'Insert screw number two'},
        {'Operation': 'E', 'Description': 'Place the piston in the barrel hole and push it to connect it to the back '
                                          'section of the cylinder'},
        {'Operation': 'F', 'Description': 'Insert the top section in the piston rod and connect it to the barrel'},
        {'Operation': 'G', 'Description': 'Insert screw number three'},
        {'Operation': 'H', 'Description': 'Insert screw number four'},
        {'Operation': 'I', 'Description': 'Screw in the nut in the piston rod'},
        {'Operation': 'J', 'Description': 'Insert the Cylinder Clevis and connect it to the section.'},
        {'Operation': 'K', 'Description': 'Insert the connector push-in fitting'},
        {'Operation': 'L', 'Description': 'Insert the connector push-in L-fitting'}
    ]
    

    df = pd.DataFrame(tab_data)
    st.image('images/Complex2_assembly.png')
    st.dataframe(df, hide_index=True, use_container_width=True)


def  RodClevis_operations():
    tab_data = [
        {'Operation': 'A', 'Description': 'Position the cylinder barrel in the vertical in a flat surface'},
        {'Operation': 'B', 'Description': 'Connect the back section and the cylinder barrel'},
        {'Operation': 'C', 'Description': 'Insert screw number one'},
        {'Operation': 'D', 'Description': 'Insert screw number two'},
        {'Operation': 'E', 'Description': 'Place the piston in the barrel hole and push it to connect it to the back '
                                          'section of the cylinder'},
        {'Operation': 'F', 'Description': 'Insert the top section in the piston rod and connect it to the barrel'},
        {'Operation': 'G', 'Description': 'Insert screw number three'},
        {'Operation': 'H', 'Description': 'Insert screw number four'},
        {'Operation': 'I', 'Description': 'Screw in the nut in the piston rod'},
        {'Operation': 'J', 'Description': 'Screw in the Rod Clevis in the piston rod'},
        {'Operation': 'K', 'Description': 'Connect the Rod Clevis Pin to the Rod Clevis'}
    ]

    df = pd.DataFrame(tab_data)
    st.image('images/Rod_Clevis_assembly.png')
    st.dataframe(df, hide_index=True, use_container_width=True)


def mixed_connectors_operations():
    tab_data = [
        {'Operation': 'A', 'Description': 'Position the cylinder barrel in the vertical in a flat surface'},
        {'Operation': 'B', 'Description': 'Connect the back section and the cylinder barrel'},
        {'Operation': 'C', 'Description': 'Insert screw number one'},
        {'Operation': 'D', 'Description': 'Insert screw number two'},
        {'Operation': 'E', 'Description': 'Place the piston in the barrel hole and push it to connect it to the back '
                                          'section of the cylinder'},
        {'Operation': 'F', 'Description': 'Insert the top section in the piston rod and connect it to the barrel'},
        {'Operation': 'G', 'Description': 'Insert screw number three'},
        {'Operation': 'H', 'Description': 'Insert screw number four'},
        {'Operation': 'I', 'Description': 'Screw in the nut in the piston rod'},
        {'Operation': 'J', 'Description': 'Insert the connector push-in fitting'},
        {'Operation': 'K', 'Description': 'Insert the connector push-in L-fitting'}
    ]

    df = pd.DataFrame(tab_data)
    st.image('images/op3_connectors.png')
    st.dataframe(df, hide_index=True, use_container_width=True)


def find_quality_orders():
    data_quality_orders = collection22.find({}, {'_id': 0, 'Number': 1, 'Order Line': 1,
                                                 'Reference': 1, 'Delivery date': 1, 'Description': 1, 'Model': 1,
                                                 'Quantity': 1, 'Color': 1, 'Dimensions': 1})

    for row in data_quality_orders:
        quality_orders = collection3.insert_one(
            {'Number': row['Number'],
             'Order Line': row['Order Line'], 'Reference': row['Reference'], 'Delivery date': row['Delivery date'],
             'Description': row['Description'], 'Model': row['Model'],
             'Quantity': row['Quantity'], 'Color': row['Color'], 'Dimensions': row['Dimensions']})

    collection22.drop()


def _get_order_id_for_phase(order_doc, game_phase):
    if not order_doc:
        return "Waiting"
    if game_phase == "Game 1":
        return order_doc.get("Order Number") or order_doc.get("Number", "Waiting")
    return order_doc.get("Order Line", "Waiting")


def _fetch_next_queue_order():
    return collection21.find_one(sort=[('priority', 1), ('_id', 1)])


def _assign_next_queue_order():
    # Atomic pop prevents two stations from receiving the same order.
    return collection21.find_one_and_delete({}, sort=[('priority', 1), ('_id', 1)])


def _send_order_to_quality(order_doc, game_phase):
    if not order_doc:
        return

    if game_phase == "Game 1":
        order_number = order_doc.get('Order Number') or order_doc.get('Number')
        if not order_number:
            return
        find_for_quality = collection22.find({'Number': order_number},
                                             {'_id': 0, 'Number': 1, 'Order Line': 1,
                                              'Reference': 1, 'Delivery date': 1,
                                              'Description': 1, 'Model': 1, 'Quantity': 1,
                                              'Color': 1, 'Dimensions': 1})
        for doc in find_for_quality:
            collection3.insert_one(doc)

    if game_phase == "Game 2":
        order_line = order_doc.get('Order Line')
        if not order_line:
            return
        find_for_quality = collection22.find_one({'Order Line': order_line},
                                                 {'_id': 0, 'Number': 1, 'Order Line': 1,
                                                  'Reference': 1, 'Delivery date': 1,
                                                  'Description': 1, 'Model': 1, 'Quantity': 1,
                                                  'Color': 1, 'Dimensions': 1})
        if find_for_quality:
            collection3.insert_one(find_for_quality)


def _get_station_order_rows(order_doc, game_phase):
    if not order_doc:
        return []

    if game_phase == "Game 1":
        order_number = order_doc.get('Order Number') or order_doc.get('Number')
        if not order_number:
            return []
        return list(collection22.find({'Number': order_number},
                                      {'_id': 0, 'Number': 1, 'Order Line': 1,
                                       'Reference': 1, 'Delivery date': 1,
                                       'Description': 1, 'Model': 1, 'Quantity': 1,
                                       'Color': 1, 'Dimensions': 1}))

    order_line = order_doc.get('Order Line')
    if not order_line:
        return []
    row = collection22.find_one({'Order Line': order_line},
                                {'_id': 0, 'Number': 1, 'Order Line': 1,
                                 'Reference': 1, 'Delivery date': 1,
                                 'Description': 1, 'Model': 1, 'Quantity': 1,
                                 'Color': 1, 'Dimensions': 1})
    return [row] if row else []


def fetch_order_info():
    document = collection18.find_one()
    game_phase = document.get('Game Phase')

    next_order = _fetch_next_queue_order()
    next_id = _get_order_id_for_phase(next_order, game_phase)

    count = collection21.count_documents({})
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    with c6:
        st.button(f"Queue: {count}", type="primary")

    with st.container(border=True):
        st.write(f':blue[Next order to assemble: ] {next_id}')

    return game_phase


def handle_buttons(station_id, game_phase):
    _ensure_station_state(station_id)
    c1, c2, c3, c4 = st.columns(4)

    with c1:
        start = st.button(
            "Start",
            key=_station_key(station_id, 'start_assembly'),
            use_container_width=True,
            type="primary",
            help='Click here when you start assembling the next order from queue.'
        )

        if start:
            assigned_order = _assign_next_queue_order()

            if not assigned_order:
                st.warning("No orders available in queue.")
                return

            st.session_state[_station_key(station_id, "current_order")] = assigned_order
            st.session_state[_station_key(station_id, "current_label")] = _get_order_id_for_phase(
                assigned_order,
                game_phase
            )

            _send_order_to_quality(assigned_order, game_phase)
            st_autorefresh(limit=2, key=_station_key(station_id, "refresh"))


def display_images(station_id, game_phase):
    _ensure_station_state(station_id)
    current_order = st.session_state[_station_key(station_id, "current_order")]
    current_label = st.session_state[_station_key(station_id, "current_label")]

    if not current_order:
        st.caption("Waiting for the next order to assemble.")
        return

    st.caption(f"The order being assembled is: {current_label}")

    rows_df = pd.DataFrame(_get_station_order_rows(current_order, game_phase))
    if rows_df.empty:
        st.info("Order details are not available in AssemblyOrdersProcess yet.")
        return

    if 'Quantity' in rows_df.columns:
        columns = ['Number', 'Order Line', 'Reference', 'Quantity', 'Delivery date',
                   'Model', 'Description', 'Color', 'Dimensions']
        rows_df = rows_df.reindex(columns=columns)

    st.dataframe(rows_df,
                 column_config={
                     "Number": "Number",
                     "Order Line": "Order line",
                     'Reference': "Reference",
                     'Quantity': "Quantity",
                     'Delivery date': "Delivery date",
                     'Model': "Model",
                     'Description': "Description",
                     'Color': "Color",
                     'Dimensions': "Dimensions"
                 },
                 hide_index=True)
