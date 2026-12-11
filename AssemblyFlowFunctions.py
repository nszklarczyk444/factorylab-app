"""Serial assembly WS1 -> WS2 for all three rounds.

Rounds and the values stored in GamePhaseConfig (unchanged for compatibility):
    Round 1 -> "Round 1", Round 2 -> "Game 1", Round 3 -> "Game 2".

Flow of one unit (Round 1 and 2: a whole order; Round 3: one cylinder = one order line):
    logistics Finish -> WS1.1 (operations A-D) -> WS1.2 (operations E-I) -> WS2 -> Quality Control.
WS1.1 and WS1.2 are separate stations (own queue, Start/Finish and cycle time) operated on one shared
tablet: the WS1 page shows both panels side by side. WS1.1 hands the base directly to WS1.2.
Round 1: the logistics operator carries the boxes WS1 -> WS2, WS2 -> Quality and Quality -> Dispatch.
The app detects automatically when a box is ready and shows it to logistics ("Boxes to collect");
no click is needed for the delivery: a box disappears from the list when the next station starts
working on it (WS2 Start, quality decision, Dispatch). Rounds 2 and 3: stations hand over directly.
Round 3 rework: Quality Control sends a disapproved cylinder to the station that made the
error (front of its queue); after Finish there it goes straight back to Quality Control.

The state is stored in MongoDB ('AssemblyFlow'), so a page reload on a tablet keeps the
work in progress. Every Start/Finish is written to the event log (KPIFunctions) for the KPIs.
"""
import datetime

import pandas as pd
import streamlit as st
from pymongo import MongoClient, ReturnDocument

from KPIFunctions import event_log, log_event

ROUND1, ROUND2, ROUND3 = "Round 1", "Game 1", "Game 2"
PHASE_OPTIONS = (ROUND1, ROUND2, ROUND3)
PHASE_LABELS = {ROUND1: "Round 1", ROUND2: "Round 2", ROUND3: "Round 3"}

# The Assembly1/Assembly2 menu entries (and the existing user roles) act as WS1/WS2.
STATION_NAMES = {"Assembly1": "WS1", "Assembly2": "WS2"}

client = MongoClient("mongodb://localhost:27017/")
db = client['local']
collection3 = db['qualityOrders']
collection18 = db['GamePhaseConfig']
expedition_orders = db['expeditionOrders']
rework_tracking = db['qualityReworkTracking']
flow = db['AssemblyFlow']

FLOW_COLLECTIONS = ['AssemblyFlow', 'StationCycleTimes', 'Round1Flow']

S_WS1_QUEUE = 'WS1 queue'              # data created before the WS1.1/WS1.2 split
S_WS1_PROGRESS = 'WS1 in progress'      # data created before the WS1.1/WS1.2 split
S_WS11_QUEUE = 'WS1.1 queue'
S_WS11_PROGRESS = 'WS1.1 in progress'
S_WS12_QUEUE = 'WS1.2 queue'
S_WS12_PROGRESS = 'WS1.2 in progress'
S_TRANSPORT = 'Awaiting transport'
S_WS2_QUEUE = 'WS2 queue'
S_WS2_PROGRESS = 'WS2 in progress'
S_QUALITY = 'Sent to quality'

STATIONS = ('WS1.1', 'WS1.2', 'WS2')
QUEUE = {'WS1.1': S_WS11_QUEUE, 'WS1.2': S_WS12_QUEUE, 'WS2': S_WS2_QUEUE}
PROGRESS = {'WS1.1': S_WS11_PROGRESS, 'WS1.2': S_WS12_PROGRESS, 'WS2': S_WS2_PROGRESS}
NEXT_STATUS = {'WS1.1': S_WS12_QUEUE, 'WS1.2': S_WS2_QUEUE, 'WS2': S_QUALITY}
# Statuses that count as waiting / in progress. Older statuses ('WS1 ...' before the WS1.1/WS1.2 split,
# 'Awaiting transport' before the Round 1 transport change) are accepted so no order gets stuck.
QUEUE_STATUSES = {'WS1.1': [S_WS11_QUEUE, S_WS1_QUEUE], 'WS1.2': [S_WS12_QUEUE],
                  'WS2': [S_WS2_QUEUE, S_TRANSPORT]}
PROGRESS_STATUSES = {'WS1.1': [S_WS11_PROGRESS, S_WS1_PROGRESS], 'WS1.2': [S_WS12_PROGRESS],
                     'WS2': [S_WS2_PROGRESS]}
STATION_COLORS = {'WS1.1': '#315A92', 'WS1.2': '#1F7A4D', 'WS2': '#315A92'}

ORDER_FIELDS = ['Number', 'Order Line', 'Reference', 'Delivery date', 'Description', 'Model',
                'Quantity', 'Color', 'Dimensions']

# Materials in the order of the "Quantity 1".."Quantity 13" fields of LogisticsOrders.
MATERIALS = {
    1: ('Barrel', 'barrel.png'), 2: ('Bearing cap', 'bearing_cap.png'),
    3: ('Push-in L-fitting', 'push_L_fitting.png'), 4: ('Piston', 'piston.png'),
    5: ('End cap', 'end_cap.png'), 6: ('Push-in fitting', 'push_in_fitting.png'),
    7: ('Nut', 'nut.png'), 8: ('Swivel flange', 'swivel_flange.png'),
    9: ('Cylinder clevis', 'CylinderClevis.png'), 10: ('Rod clevis', 'RodClevis.png'),
    11: ('Rod clevis pin', 'RodClevisPin.png'), 12: ('Screw', 'screw.png'),
    13: ('Small screw', 'SmallScrew.png'),
}
BOX_WS1 = (1, 2, 4, 5, 7, 12)        # base: barrel, caps, piston, nut, 4 screws
BOX_WS2 = (3, 6, 8, 9, 10, 11, 13)   # accessories: fittings, flange/clevis, rod clevis + pin, small screws

MODEL_IMAGES = {
    "Complex1 cylinder": 'images/Complex_assembly.png',
    "Rod Clevis cylinder": 'images/Rod_Clevis_assembly.png',
    "Dual-fit cylinder": 'images/op3_connectors.png',
}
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
    "Complex1 cylinder": [
        {'Operation': 'J', 'Description': 'Insert the swivel flange and connect it to the section.'},
        {'Operation': 'K', 'Description': 'Insert the connector push-in fitting'},
        {'Operation': 'L', 'Description': 'Insert the connector push-in L-fitting'},
    ],
    "Rod Clevis cylinder": [
        {'Operation': 'J', 'Description': 'Screw in the Rod Clevis in the piston rod'},
        {'Operation': 'K', 'Description': 'Connect the Rod Clevis Pin to the Rod Clevis'},
    ],
    "Dual-fit cylinder": [
        {'Operation': 'J', 'Description': 'Insert the connector push-in fitting'},
        {'Operation': 'K', 'Description': 'Insert the connector push-in L-fitting'},
    ],
}
WS11_OPERATIONS = WS1_OPERATIONS[:4]   # A-D: barrel, back section, screws 1-2
WS12_OPERATIONS = WS1_OPERATIONS[4:]   # E-I: piston, top section, screws 3-4, nut
NO_ORDER_MESSAGE = "The assembly instructions will appear after you start an order."


# ---------------------------------------------------------------- phase helpers

def get_phase():
    document = collection18.find_one()
    return document.get('Game Phase') if document else None


def phase_label(phase):
    return PHASE_LABELS.get(phase, phase)


def _now():
    return datetime.datetime.now()


def _time_dict(moment):
    return {'Date': moment.strftime('%Y-%m-%d'), 'Time': moment.strftime('%H:%M:%S')}


# ---------------------------------------------------------------- flow (database)

def queue_for_ws1(phase, unit, rows):
    """Logistics finished picking: the unit enters the WS1 queue.
    unit = order number (Round 1 and 2) or order line (Round 3)."""
    rows = [{k: row.get(k) for k in ORDER_FIELDS} for row in rows if row]
    if not rows or flow.find_one({'Unit': unit}):
        return None
    now = _now()
    document = {
        'Unit': unit, 'Phase': phase,
        'Number': rows[0].get('Number'), 'Order Line': rows[0].get('Order Line'),
        'Model': rows[0].get('Model'),
        'Quantity': sum(int(r.get('Quantity') or 0) for r in rows),
        'Rows': rows, 'Rework': False, 'priority': 1,
        'Status': S_WS11_QUEUE, 'Status Since': now, 'Picking Finished Time': _time_dict(now),
    }
    flow.insert_one(document)
    return document


def station_current_order(station):
    return flow.find_one({'Status': {'$in': PROGRESS_STATUSES[station]}})


def station_queue(station):
    return list(flow.find({'Status': {'$in': QUEUE_STATUSES[station]}},
                          sort=[('priority', 1), ('Status Since', 1), ('_id', 1)]))


def start_station(station):
    """Take the next unit from the station queue (rework first). One unit at a time per station."""
    if station_current_order(station):
        return None
    now = _now()
    started = flow.find_one_and_update(
        {'Status': {'$in': QUEUE_STATUSES[station]}},
        {'$set': {'Status': PROGRESS[station], 'Status Since': now, 'Start Time': now}},
        sort=[('priority', 1), ('Status Since', 1), ('_id', 1)],
        return_document=ReturnDocument.AFTER)
    if started:
        log_event('ws_start', unit=started['Unit'], order_line=started.get('Order Line'), station=station,
                  quantity=started.get('Quantity'), model=started.get('Model'), number=started.get('Number'),
                  details={'rework': bool(started.get('Rework'))}, ts=now)
    return started


def _next_status(order, station):
    if order.get('Rework'):
        return S_QUALITY
    # WS1.1 -> WS1.2 (handed over directly) -> WS2 (Round 1: logistics is notified, boxes_to_collect)
    return NEXT_STATUS[station]


def finish_station(station):
    order = station_current_order(station)
    if not order:
        return None
    now = _now()
    next_status = _next_status(order, station)
    updated = flow.find_one_and_update(
        {'_id': order['_id'], 'Status': {'$in': PROGRESS_STATUSES[station]}},
        {'$set': {'Status': next_status, 'Status Since': now, 'priority': 1,
                  f'{station} Finish Time': _time_dict(now)},
         '$unset': {'Start Time': ''}},
        return_document=ReturnDocument.AFTER)
    if not updated:
        return None
    start = order.get('Start Time') or now
    log_event('ws_finish', unit=order['Unit'], order_line=order.get('Order Line'), station=station,
              quantity=order.get('Quantity'), model=order.get('Model'), number=order.get('Number'),
              details={'start': start, 'duration_s': round((now - start).total_seconds(), 1),
                       'rework': bool(order.get('Rework')), 'next': next_status}, ts=now)
    if next_status == S_QUALITY:
        for row in order.get('Rows', []):
            collection3.insert_one({k: row.get(k) for k in ORDER_FIELDS})
        if order.get('Rework'):
            flow.update_one({'_id': order['_id']}, {'$set': {'Rework': False}})
    return updated


def _from_time_dict(value):
    try:
        return datetime.datetime.strptime(f"{value['Date']} {value['Time']}", '%Y-%m-%d %H:%M:%S')
    except (KeyError, TypeError, ValueError):
        return None


def boxes_to_collect():
    """Round 1: boxes the logistics operator has to carry, detected from the state of the flow.
    A box disappears when the next station starts working on it - no delivery click is needed."""
    boxes = []
    # WS1.2 -> WS2: finished at WS1.2, WS2 has not started it yet
    for d in flow.find({'Status': {'$in': QUEUE_STATUSES['WS2']}, 'Phase': ROUND1, 'Rework': {'$ne': True}}):
        boxes.append({'key': f"WS1-{d['Unit']}", 'order': d['Unit'], 'model': d.get('Model'),
                      'quantity': d.get('Quantity'), 'from': 'WS1.2', 'to': 'WS2',
                      'since': _from_time_dict(d.get('WS1.2 Finish Time') or d.get('WS1 Finish Time'))})
    # WS2 -> Quality: in the quality list without a decision yet (disapproved boxes stay at quality)
    for row in collection3.find():
        if rework_tracking.find_one({'Order Line': row.get('Order Line'), 'disapproval_count': {'$gt': 0}}):
            continue
        d = flow.find_one({'Unit': str(row.get('Number')), 'Phase': ROUND1})
        boxes.append({'key': f"WS2-{row.get('Order Line')}", 'order': row.get('Number'), 'model': row.get('Model'),
                      'quantity': row.get('Quantity'), 'from': 'WS2', 'to': 'Quality',
                      'since': _from_time_dict(d.get('WS2 Finish Time')) if d else None})
    # Quality -> Dispatch: approved, not dispatched yet
    for row in expedition_orders.find():
        approved = event_log.find_one({'event': 'qc_approve', 'order_line': str(row.get('Order Line'))},
                                      sort=[('ts', -1)])
        boxes.append({'key': f"QC-{row.get('Order Line')}", 'order': row.get('Number'), 'model': row.get('Model'),
                      'quantity': row.get('Quantity'), 'from': 'Quality', 'to': 'Dispatch',
                      'since': approved['ts'] if approved else None})
    boxes.sort(key=lambda b: (b['since'] is None, b['since'] or datetime.datetime.max))
    return boxes


def send_back_for_rework(quality_order, station):
    """Round 3: a disapproved cylinder goes to the front of the queue of the station that made the error."""
    unit = quality_order['Order Line']
    station = 'WS1.1' if station == 'WS1' else station
    now = _now()
    update = {'$set': {'Status': QUEUE[station], 'Status Since': now, 'priority': 0,
                       'Rework': True, 'Rework Station': station}}
    if flow.find_one_and_update({'Unit': unit}, update) is None:
        row = {k: quality_order.get(k) for k in ORDER_FIELDS}
        flow.insert_one({'Unit': unit, 'Phase': ROUND3, 'Number': row['Number'], 'Order Line': unit,
                         'Model': row['Model'], 'Quantity': int(row.get('Quantity') or 1), 'Rows': [row],
                         'Status': QUEUE[station], 'Status Since': now, 'priority': 0,
                         'Rework': True, 'Rework Station': station})


def station_counts():
    """Units per area for the supervisor's workstation chart."""
    def count(*statuses):
        return flow.count_documents({'Status': {'$in': list(statuses)}})
    to_collect = len(boxes_to_collect()) if get_phase() == ROUND1 else 0
    counts = {s: count(*QUEUE_STATUSES[s], *PROGRESS_STATUSES[s]) for s in STATIONS}
    counts['WS1'] = counts['WS1.1'] + counts['WS1.2']
    counts['Transport'] = to_collect
    return counts


def split_boxes(quantities):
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
    """Redraw at once so buttons and lists show the new state; the toast survives the rerun."""
    st.session_state['flow_flash'] = (message, icon)
    st.rerun()


def _show_flash():
    message = st.session_state.pop('flow_flash', None)
    if message:
        st.toast(message[0], icon=message[1])


def render_boxes(quantities):
    """Round 1 logistics view: the two boxes of the order being picked and their destination."""
    box_ws1, box_ws2 = split_boxes(quantities)
    col1, col2 = st.columns(2, gap='medium')
    for column, title, items in ((col1, "📦 Box 1 → deliver to WS1 (WS1.1)", box_ws1),
                                 (col2, "📦 Box 2 → deliver to WS2", box_ws2)):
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


# Built-in Streamlit auto-refresh of one part of the page. It does not need the streamlit_autorefresh
# component, which some tablets (Android) fail to load - so the list of boxes stays up to date there too.
_fragment = getattr(st, 'fragment', None) or getattr(st, 'experimental_fragment', None)
PICKUP_REFRESH_SECONDS = 10


def pickup_section():
    """Round 1 logistics view: notifications about boxes ready to be carried (no click needed)."""
    if _fragment is None:
        _pickup_content()
    else:
        _pickup_fragment()


def _pickup_content():
    boxes = boxes_to_collect()
    keys = {b['key'] for b in boxes}
    seen = st.session_state.get('pickup_seen')
    if seen is not None:   # notify only about boxes that appeared since the last refresh
        for b in boxes:
            if b['key'] not in seen:
                st.toast(f"Box ready at {b['from']}: order {b['order']} → {b['to']}", icon='📦')
    st.session_state['pickup_seen'] = keys

    st.subheader(f"📦 Boxes to collect ({len(boxes)})",
                 help="Boxes finished at a station that you have to carry to the next one. A box disappears "
                      "automatically when the next station starts working on it – no need to confirm the delivery.")
    if not boxes:
        st.caption("No boxes waiting. A box appears here as soon as a station finishes it.")
    now = datetime.datetime.now()
    for b in boxes:
        waited = ''
        if b['since']:
            seconds = max(0, int((now - b['since']).total_seconds()))
            waited = f" · waiting {seconds // 60}:{seconds % 60:02d} min"
        with st.container(border=True):
            st.markdown(f"**Collect at {b['from']} → bring to {b['to']}** · order {b['order']} · "
                        f"{b['model'] or ''} · {b['quantity'] or ''} cyl.{waited}")
    st.title("")


if _fragment is not None:
    _pickup_fragment = _fragment(run_every=PICKUP_REFRESH_SECONDS)(_pickup_content)


def _order_table(order):
    rows_df = pd.DataFrame(order.get('Rows', []))
    if rows_df.empty:
        return
    rows_df = rows_df.reindex(columns=['Number', 'Order Line', 'Reference', 'Quantity', 'Delivery date',
                                       'Model', 'Description', 'Color', 'Dimensions'])
    st.dataframe(rows_df, column_config={"Order Line": "Order line"}, hide_index=True)


def _instructions(station, order):
    """Instructions of this station's stage, for the model of the order assigned to the station."""
    if not order:
        st.info(NO_ORDER_MESSAGE)
        return
    model = order.get('Model')
    if station == 'WS1.1':
        st.caption("WS1.1: operations A–D (barrel, back section, screws 1–2), then hand the base to WS1.2.")
        operations = WS11_OPERATIONS
    elif station == 'WS1.2':
        st.caption("WS1.2: operations E–I (piston, top section, screws 3–4, nut).")
        operations = WS12_OPERATIONS
    else:
        st.caption("WS2 mounts the accessories on the base from WS1.")
        operations = WS2_OPERATIONS.get(model, [])
    if operations and station == 'WS2':
        st.dataframe(pd.DataFrame(operations), hide_index=True, use_container_width=True)
    elif operations:
        # narrow panels (two stations on one tablet): wrapped text instead of a table that cuts the text
        st.markdown('\n'.join(f"- **{op['Operation']}** – {op['Description']}" for op in operations))
    else:
        st.warning(f"No instructions defined for the model '{model}'. Call the instructor.")
    if model in MODEL_IMAGES:
        if station == 'WS2':
            st.image(MODEL_IMAGES[model])
        else:
            with st.expander(f"Drawing – {model}"):
                st.image(MODEL_IMAGES[model])


def _finish_target(finished, phase):
    status = finished['Status']
    if status == S_QUALITY:
        return "sent to Quality Control"
    if status == S_WS12_QUEUE:
        return "passed to WS1.2"
    if phase == ROUND1:
        return "logistics is notified to bring the box to WS2"
    return "sent to WS2"


def _station_panel(station, phase):
    """One workstation: queue, Start/Finish, current order and its instructions."""
    color = STATION_COLORS.get(station, '#315A92')
    st.markdown(f"<div style='background:{color};color:white;font-weight:700;font-size:22px;"
                f"text-align:center;border-radius:8px;padding:6px'>{station}</div>", unsafe_allow_html=True)
    queue = station_queue(station)
    current = station_current_order(station)
    next_unit = queue[0]['Unit'] if queue else "Waiting"
    st.write(f':blue[Next order:] {next_unit} · queue: {len(queue)}')

    b1, b2 = st.columns(2)
    with b1:
        if st.button("Start", key=f"ws_start_{station}", type="primary", use_container_width=True,
                     disabled=current is not None,
                     help=f'{station}: click when you start the next order from the queue.'):
            started = start_station(station)
            if started is None:
                st.warning("No orders available in queue.")
            else:
                _rerun_with_message(f"{station} started order {started['Unit']}", '▶️')
    with b2:
        if st.button("Finish", key=f"ws_finish_{station}", type="primary", use_container_width=True,
                     disabled=current is None,
                     help=f'{station}: click when the order is finished at this station.'):
            finished = finish_station(station)
            if finished:
                _rerun_with_message(f"{station} finished order {finished['Unit']} – "
                                    f"{_finish_target(finished, phase)}", '✔️')

    if current:
        st.caption(f"{station} is assembling order: {current['Unit']}")
        if current.get('Rework'):
            st.warning(f"⚠️ Rework: this cylinder was disapproved by Quality Control because of an error at "
                       f"{station}. After Finish it goes back to Quality Control.")
        if station == 'WS2':
            _order_table(current)
        else:
            st.markdown(f"**Order {current['Unit']}** · {current.get('Model', '')} · "
                        f"**{current.get('Quantity', '')} cylinders**")
        if station == 'WS2' and phase == ROUND1:
            st.info("Box 2 with the accessories for this order was delivered to WS2 by logistics.")
    else:
        st.caption(f"{station} is waiting for the next order.")
    _instructions(station, current)


def station_page(station_id):
    page = STATION_NAMES.get(station_id, 'WS1')
    phase = get_phase()
    if page == 'WS1':
        st.title('WS1 – base assembly (WS1.1 + WS1.2)',
                 help="Two stations on one tablet: **WS1.1** does operations A–D and passes the base to **WS1.2**, "
                      "which does operations E–I. Each operator uses only the buttons of his own station. "
                      "If you have questions, talk with your teammates or call the instructor.")
        _show_flash()
        left, right = st.columns(2, gap='medium')
        with left:
            with st.container(border=True):
                _station_panel('WS1.1', phase)
        with right:
            with st.container(border=True):
                _station_panel('WS1.2', phase)
    else:
        st.title('WS2 – accessories and final assembly',
                 help="WS2 mounts the accessories on the base from WS1.2. Click **Start** when you begin an order "
                      "and **Finish** when it is done. If you have questions, talk with your teammates or call the "
                      "instructor.")
        _show_flash()
        _station_panel('WS2', phase)
