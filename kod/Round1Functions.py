"""Round 1 support for the UC Factory Lab app.

Round 1 reuses the Round 2 logic (stored in MongoDB as "Game 1") everywhere
except assembly and logistics:

* assembly is serial: WS1 builds the cylinder base, WS2 mounts the accessories;
* logistics picks one order into two boxes (Box 1 -> WS1, Box 2 -> WS2);
* after WS1 finishes, the order waits until logistics transports it to WS2;
* WS2 sends the finished order to Quality Control when it clicks Finish.

The state of every order in this flow is kept in the MongoDB collection
'Round1Flow', so a station page survives a browser reload on the shared tablet.
Stored phase values: "Round 1" (new), "Game 1" (= Round 2), "Game 2" (= Round 3).
"""
import datetime

import pandas as pd
import streamlit as st
from pymongo import MongoClient, ReturnDocument

ROUND1 = "Round 1"

# Values stored in GamePhaseConfig and the round names shown in the interface.
# "Game 1" and "Game 2" stay as stored values for compatibility with existing data.
PHASE_OPTIONS = ("Round 1", "Game 1", "Game 2")
PHASE_LABELS = {"Round 1": "Round 1", "Game 1": "Round 2", "Game 2": "Round 3"}

# In Round 1 the Assembly1/Assembly2 menu entries act as the serial stations.
STATION_NAMES = {"Assembly1": "WS1", "Assembly2": "WS2"}

client = MongoClient("mongodb://localhost:27017/")
db = client['local']
collection3 = db['qualityOrders']
collection18 = db['GamePhaseConfig']
round1_flow = db['Round1Flow']

ROUND1_COLLECTIONS = ['Round1Flow']

S_WS1_QUEUE = 'WS1 queue'
S_WS1_PROGRESS = 'WS1 in progress'
S_TRANSPORT = 'Awaiting transport'
S_WS2_QUEUE = 'WS2 queue'
S_WS2_PROGRESS = 'WS2 in progress'
S_QUALITY = 'Sent to quality'

STATION_FLOW = {
    'WS1': {'queue': S_WS1_QUEUE, 'progress': S_WS1_PROGRESS, 'done': S_TRANSPORT,
            'start': 'WS1 Start Time', 'finish': 'WS1 Finish Time'},
    'WS2': {'queue': S_WS2_QUEUE, 'progress': S_WS2_PROGRESS, 'done': S_QUALITY,
            'start': 'WS2 Start Time', 'finish': 'WS2 Finish Time'},
}

ORDER_FIELDS = ['Number', 'Order Line', 'Reference', 'Delivery date', 'Description', 'Model',
                'Quantity', 'Color', 'Dimensions']

# Materials in the same order as the "Quantity 1".."Quantity 13" fields of LogisticsOrders.
MATERIALS = {
    1: ('Barrel', 'barrel.png'),
    2: ('Bearing cap', 'bearing_cap.png'),
    3: ('Push-in L-fitting', 'push_L_fitting.png'),
    4: ('Piston', 'piston.png'),
    5: ('End cap', 'end_cap.png'),
    6: ('Push-in fitting', 'push_in_fitting.png'),
    7: ('Nut', 'nut.png'),
    8: ('Swivel flange', 'swivel_flange.png'),
    9: ('Cylinder clevis', 'CylinderClevis.png'),
    10: ('Rod clevis', 'RodClevis.png'),
    11: ('Rod clevis pin', 'RodClevisPin.png'),
    12: ('Screw', 'screw.png'),
    13: ('Small screw', 'SmallScrew.png'),
}
# Box 1: cylinder base (body, caps, piston, nut, 4 screws) -> WS1.
# Box 2: accessories (fittings, flange/clevis, rod clevis + pin, small screws) -> WS2.
BOX_WS1 = (1, 2, 4, 5, 7, 12)
BOX_WS2 = (3, 6, 8, 9, 10, 11, 13)

# Work instructions split by station (same wording and letters as the full instructions).
WS1_OPERATIONS = [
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
]

WS2_OPERATIONS = {
    "Complex1 cylinder": ('images/Complex_assembly.png', [
        {'Operation': 'J', 'Description': 'Insert the swivel flange and connect it to the section.'},
        {'Operation': 'K', 'Description': 'Insert the connector push-in fitting'},
        {'Operation': 'L', 'Description': 'Insert the connector push-in L-fitting'},
    ]),
    "Complex2 cylinder": ('images/Complex2_assembly.png', [
        {'Operation': 'J', 'Description': 'Insert the Cylinder Clevis and connect it to the section.'},
        {'Operation': 'K', 'Description': 'Insert the connector push-in fitting'},
        {'Operation': 'L', 'Description': 'Insert the connector push-in L-fitting'},
    ]),
    "Rod Clevis cylinder": ('images/Rod_Clevis_assembly.png', [
        {'Operation': 'J', 'Description': 'Screw in the Rod Clevis in the piston rod'},
        {'Operation': 'K', 'Description': 'Connect the Rod Clevis Pin to the Rod Clevis'},
    ]),
    "Dual-fit cylinder": ('images/op3_connectors.png', [
        {'Operation': 'J', 'Description': 'Insert the connector push-in fitting'},
        {'Operation': 'K', 'Description': 'Insert the connector push-in L-fitting'},
    ]),
}


# ---------------------------------------------------------------- phase helpers

def get_phase():
    document = collection18.find_one()
    if document:
        return document.get('Game Phase')
    return None


def is_round1_active():
    return get_phase() == ROUND1


def phase_label(phase):
    return PHASE_LABELS.get(phase, phase)


# ---------------------------------------------------------------- flow (database)

def _now():
    return datetime.datetime.now()


def _time_dict(moment):
    return {'Date': moment.strftime('%Y-%m-%d'), 'Time': moment.strftime('%H:%M:%S')}


def queue_order_for_ws1(number, rows):
    """Called by logistics when picking is finished: Box 1 goes to WS1, Box 2 to WS2."""
    rows = [{k: row.get(k) for k in ORDER_FIELDS} for row in rows if row]
    if not rows or round1_flow.find_one({'Number': number}):
        return None
    now = _now()
    first = rows[0]
    document = {
        'Number': number,
        'Order Line': first.get('Order Line'),
        'Model': first.get('Model'),
        'Quantity': sum(int(r.get('Quantity') or 0) for r in rows),
        'Rows': rows,
        'Status': S_WS1_QUEUE,
        'Status Since': now,
        'Picking Finished Time': _time_dict(now),
    }
    round1_flow.insert_one(document)
    return document


def station_current_order(station):
    return round1_flow.find_one({'Status': STATION_FLOW[station]['progress']})


def station_queue(station):
    return list(round1_flow.find({'Status': STATION_FLOW[station]['queue']},
                                 sort=[('Status Since', 1), ('_id', 1)]))


def start_station(station):
    """Take the next order from the station queue. One order at a time per station."""
    flow = STATION_FLOW[station]
    if station_current_order(station):
        return None
    now = _now()
    return round1_flow.find_one_and_update(
        {'Status': flow['queue']},
        {'$set': {'Status': flow['progress'], 'Status Since': now, flow['start']: _time_dict(now)}},
        sort=[('Status Since', 1), ('_id', 1)],
        return_document=ReturnDocument.AFTER)


def finish_station(station):
    """WS1 -> waits for transport. WS2 -> order goes to Quality Control (as in Round 2)."""
    flow = STATION_FLOW[station]
    now = _now()
    order = round1_flow.find_one_and_update(
        {'Status': flow['progress']},
        {'$set': {'Status': flow['done'], 'Status Since': now, flow['finish']: _time_dict(now)}},
        return_document=ReturnDocument.AFTER)
    if order and station == 'WS2':
        for row in order.get('Rows', []):
            collection3.insert_one({k: row.get(k) for k in ORDER_FIELDS})
    return order


def orders_awaiting_transport():
    return list(round1_flow.find({'Status': S_TRANSPORT}, sort=[('Status Since', 1), ('_id', 1)]))


def transport_to_ws2(number):
    now = _now()
    return round1_flow.find_one_and_update(
        {'Number': number, 'Status': S_TRANSPORT},
        {'$set': {'Status': S_WS2_QUEUE, 'Status Since': now, 'Transport Time': _time_dict(now)}},
        return_document=ReturnDocument.AFTER)


def round1_station_counts():
    """Orders per area for the supervisor's workstation chart."""
    def count(*statuses):
        return round1_flow.count_documents({'Status': {'$in': list(statuses)}})
    return {'WS1': count(S_WS1_QUEUE, S_WS1_PROGRESS),
            'Transport': count(S_TRANSPORT),
            'WS2': count(S_WS2_QUEUE, S_WS2_PROGRESS)}


def split_boxes(quantities):
    """Return (box_ws1, box_ws2) as lists of (name, image, quantity) with quantity > 0."""
    def box(indexes):
        items = []
        for idx in indexes:
            qty = quantities[idx - 1] if idx - 1 < len(quantities) else 0
            if qty:
                name, image = MATERIALS[idx]
                items.append((name, image, qty))
        return items
    return box(BOX_WS1), box(BOX_WS2)


# ---------------------------------------------------------------- interface

def _rerun_with_message(message, icon):
    """Redraw the page immediately (buttons and lists show the new state) and keep the toast."""
    st.session_state['round1_flash'] = (message, icon)
    st.rerun()


def _show_flash():
    flash = st.session_state.pop('round1_flash', None)
    if flash:
        st.toast(flash[0], icon=flash[1])

def _order_table(order):
    rows_df = pd.DataFrame(order.get('Rows', []))
    if rows_df.empty:
        return
    columns = ['Number', 'Order Line', 'Reference', 'Quantity', 'Delivery date',
               'Model', 'Description', 'Color', 'Dimensions']
    rows_df = rows_df.reindex(columns=columns)
    st.dataframe(rows_df, column_config={"Order Line": "Order line"}, hide_index=True)


def render_boxes(quantities):
    """Logistics view: the two boxes of the order being picked and where each one goes."""
    box_ws1, box_ws2 = split_boxes(quantities)
    col1, col2 = st.columns(2, gap='medium')
    for column, title, items in ((col1, "📦 Box 1 → deliver to WS1 (Assembly1)", box_ws1),
                                 (col2, "📦 Box 2 → deliver to WS2 (Assembly2)", box_ws2)):
        with column:
            with st.container(border=True):
                st.markdown(f"**{title}**")
                if not items:
                    st.caption("No materials for this box.")
                inner = st.columns(2)
                for i, (name, image, qty) in enumerate(items):
                    with inner[i % 2]:
                        st.markdown(f"{name} – **Quantity: {qty}**")
                        st.image(f'images/materials/{image}')


def round1_transport_section():
    """Logistics view: orders finished at WS1 that wait to be carried to WS2."""
    _show_flash()
    st.title("")
    st.subheader("Transport WS1 → WS2",
                 help="Orders whose base is finished at WS1. Carry them to WS2 and click "
                      "**Delivered to WS2**.")
    pending = orders_awaiting_transport()
    if not pending:
        st.caption("No orders waiting for transport.")
        return
    for order in pending:
        with st.container(border=True):
            c1, c2 = st.columns([3, 1])
            with c1:
                finished = order.get('WS1 Finish Time', {}).get('Time', '')
                st.write(f":blue[Order {order['Number']}] · {order.get('Model', '')} · "
                         f"quantity {order.get('Quantity', '')} · finished at WS1 {finished}")
            with c2:
                if st.button("Delivered to WS2", key=f"r1_transport_{order['Number']}",
                             type="primary", use_container_width=True):
                    transport_to_ws2(order['Number'])
                    _rerun_with_message(f"Order {order['Number']} delivered to WS2", '🚚')


def _instructions(station, model):
    if station == 'WS1':
        st.caption("WS1 builds the cylinder base. The steps are the same for every cylinder type.")
        st.dataframe(pd.DataFrame(WS1_OPERATIONS), hide_index=True, use_container_width=True)
        return
    models = list(WS2_OPERATIONS.keys())
    index = models.index(model) if model in models else 0
    selected = st.selectbox("Select the cylinder type to view the instructions", options=models,
                            index=index, key='round1_ws2_instruction_selector')
    image, operations = WS2_OPERATIONS[selected]
    st.caption("WS2 mounts the accessories on the base delivered from WS1.")
    st.image(image)
    st.dataframe(pd.DataFrame(operations), hide_index=True, use_container_width=True)


def round1_station_page(station_id):
    station = STATION_NAMES.get(station_id, 'WS1')
    part = "base assembly" if station == 'WS1' else "accessories and final assembly"
    st.title(f'{station} – {part}', help='''
        \n **Round 1:** WS1 builds the cylinder base, logistics carries it to WS2, WS2 mounts the accessories.
        \n If you encounter any issues or have questions, talk with your teammates or call the instructor. ''')
    st.caption("")
    _show_flash()

    queue = station_queue(station)
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    with c6:
        st.button(f"Queue: {len(queue)}", type="primary", key=f"r1_queue_{station}")
    with st.container(border=True):
        next_order = queue[0]['Number'] if queue else "Waiting"
        st.write(f':blue[Next order to assemble: ] {next_order}')

    current = station_current_order(station)
    b1, b2, b3, b4 = st.columns(4)
    with b1:
        if st.button("Start", key=f"r1_start_{station}", type="primary", use_container_width=True,
                     disabled=current is not None,
                     help='Click here when you start assembling the next order from queue.'):
            started = start_station(station)
            if started is None:
                st.warning("No orders available in queue.")
            else:
                _rerun_with_message(f"Order {started['Number']} started at {station}", '▶️')
    with b2:
        if st.button("Finish", key=f"r1_finish_{station}", type="primary", use_container_width=True,
                     disabled=current is None,
                     help='Click here when the order is finished at this station.'):
            finished = finish_station(station)
            if finished:
                target = "waiting for transport to WS2" if station == 'WS1' else "sent to Quality Control"
                _rerun_with_message(f"Order {finished['Number']} finished – {target}", '✔️')

    current = station_current_order(station)
    if current:
        st.caption(f"The order being assembled is: {current['Number']}")
        _order_table(current)
        if station == 'WS2':
            st.info("Box 2 with the accessories for this order was delivered to WS2 by logistics.")
    else:
        st.caption("Waiting for the next order to assemble.")

    st.title("")
    _instructions(station, current.get('Model') if current else None)
