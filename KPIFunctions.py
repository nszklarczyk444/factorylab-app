"""KPIs for the "Production trajectory" page, calculated only from timestamps stored in MongoDB.

New collections (existing data is not changed):
  OrderDueTimes      one document per order line when the customer order arrives:
                     exact arrival time and exact due time (to the second).
  DispatchLog        one document per order line when Expedition clicks Dispatch.
  StationCycleTimes  one document per Start/Finish at WS1 or WS2 (written by AssemblyFlowFunctions).

Definitions
  OTD                on-time orders / delivered orders x 100%. An order is delivered when all its
                     order lines (Round 3: all its cylinders) are dispatched; it is on time when the
                     last dispatch is not later than the due time.
  Lead time          customer: order arrival -> last dispatch;  release: planner's release -> last dispatch.
  Quality            accepted cylinders = every cylinder approved by Quality Control (also after rework);
                     FPY = cylinders approved the first time / cylinders inspected x 100%.
  Cycle time         Finish - Start at WS1/WS2; per cylinder = that time / cylinders in the order.
                     Averages use normal production only (rework visits are listed but not averaged).
"""
import csv
import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
from pymongo import MongoClient

client = MongoClient("mongodb://localhost:27017/")
db = client['local']
due_times = db['OrderDueTimes']
dispatch_log = db['DispatchLog']
cycle_times = db['StationCycleTimes']
released = db['TimeOrderReleased']
quality_approved = db['qualityApproved']
quality_disapproved = db['qualityDisapproved']
expedition_orders = db['expeditionOrders']
orders_concluded = db['ordersConcluded']

KPI_COLLECTIONS = ['OrderDueTimes', 'DispatchLog']


def customer_order_of(order_line):
    """'4.1' and '4.3' both belong to customer order '4' (the 'number' column of client_orders.csv)."""
    return str(order_line).split('.')[0]


def _csv_orders():
    with Path('client_orders.csv').resolve().open(mode='r') as file:
        return {row['number']: row for row in csv.DictReader(file)}


# ---------------------------------------------------------------- recording (called by the app)

def record_order_arrival(order, round_start, arrival_time=None):
    """OrderThread: store the exact arrival and due time of a generated order line."""
    customer_order = customer_order_of(order.order_line)
    row = _csv_orders().get(customer_order)
    if row is None:
        return
    due = round_start + datetime.timedelta(seconds=int(row['due_time']))
    due_times.insert_one({
        'Customer Order': customer_order, 'Order Line': order.order_line, 'Number': order.number,
        'Model': order.model, 'Order Quantity': int(row['quantity']), 'Line Quantity': int(order.quantity),
        'Arrival Time': arrival_time or datetime.datetime.now(), 'Due Time': due,
    })


def log_dispatch(expedition_order):
    """Expedition: store the exact dispatch time of the order line that was clicked."""
    dispatch_log.insert_one({
        'Customer Order': customer_order_of(expedition_order['Order Line']),
        'Order Line': expedition_order['Order Line'], 'Number': expedition_order.get('Number'),
        'Quantity': int(expedition_order.get('Quantity') or 0), 'Dispatch Time': datetime.datetime.now(),
    })


# ---------------------------------------------------------------- calculations

def _release_time(document):
    t = document.get('Released Order Time', {})
    try:
        return datetime.datetime.strptime(f"{t['Date']} {t['Time']}", "%Y-%m-%d %H:%M:%S")
    except (KeyError, ValueError):
        return None


def order_kpis():
    """One row per customer order that has arrived; OTD and lead times over delivered orders."""
    lines = list(due_times.find({}, {'_id': 0}))
    dispatches = {}
    for d in dispatch_log.find({}, {'_id': 0}):
        previous = dispatches.get(d['Order Line'])
        if previous is None or d['Dispatch Time'] > previous:
            dispatches[d['Order Line']] = d['Dispatch Time']
    releases = {}
    for r in released.find({}, {'_id': 0}):
        moment = _release_time(r)
        if moment and (r.get('Order Line') not in releases or moment < releases[r['Order Line']]):
            releases[r.get('Order Line')] = moment

    orders = {}
    for line in lines:
        orders.setdefault(line['Customer Order'], []).append(line)

    rows = []
    for number in sorted(orders, key=lambda n: int(n) if str(n).isdigit() else str(n)):
        order_lines = orders[number]
        first = order_lines[0]
        arrival = min(l['Arrival Time'] for l in order_lines)
        due = first['Due Time']
        line_ids = [l['Order Line'] for l in order_lines]
        dispatched = [dispatches[l] for l in line_ids if l in dispatches]
        line_releases = [releases[l] for l in line_ids if l in releases]
        release = min(line_releases) if line_releases else None
        delivered = len(dispatched) == len(line_ids)
        delivery = max(dispatched) if delivered else None
        rows.append({
            'Order': number, 'Model': first['Model'], 'Cylinders': first['Order Quantity'],
            'Arrival': arrival, 'Released': release, 'Due': due, 'Delivered': delivery,
            'Dispatched lines': f"{len(dispatched)}/{len(line_ids)}",
            'Lead time from arrival (min)': (delivery - arrival).total_seconds() / 60 if delivery else None,
            'Lead time from release (min)': (delivery - release).total_seconds() / 60
            if delivery and release else None,
            'Lateness (min)': (delivery - due).total_seconds() / 60 if delivery else None,
            'On time': (delivery <= due) if delivery else None,
        })

    delivered_rows = [r for r in rows if r['Delivered'] is not None]
    on_time = sum(1 for r in delivered_rows if r['On time'])
    summary = {
        'orders_arrived': len(rows), 'orders_delivered': len(delivered_rows), 'orders_on_time': on_time,
        'otd': on_time / len(delivered_rows) * 100 if delivered_rows else None,
        'avg_lead_time_arrival': _mean([r['Lead time from arrival (min)'] for r in delivered_rows]),
        'avg_lead_time_release': _mean([r['Lead time from release (min)'] for r in delivered_rows]),
    }
    return rows, summary


def _mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _qty(document):
    try:
        return int(document.get('Quantity') or 0)
    except (TypeError, ValueError):
        return 0


def quality_kpis():
    accepted = sum(_qty(d) for d in expedition_orders.find()) + sum(_qty(d) for d in orders_concluded.find())
    first_pass = sum(_qty(d) for d in quality_approved.find())
    disapproved_units = {}
    for d in quality_disapproved.find():
        disapproved_units[d.get('Order Line')] = _qty(d)
    inspected = first_pass + sum(disapproved_units.values())
    return {'accepted': accepted, 'first_pass': first_pass, 'inspected': inspected,
            'disapproved_units': sum(disapproved_units.values()),
            'fpy': first_pass / inspected * 100 if inspected else None}


def cycle_time_kpis(station):
    rows = []
    for d in cycle_times.find({'Station': station}, sort=[('Start', 1), ('_id', 1)]):
        qty = _qty(d) or 1
        rows.append({'Order': d.get('Unit'), 'Model': d.get('Model'), 'Cylinders': qty,
                     'Start': d.get('Start'), 'Finish': d.get('Finish'),
                     'Cycle time per order (s)': d.get('Duration (s)'),
                     'Cycle time per cylinder (s)': round(d.get('Duration (s)', 0) / qty, 1),
                     'Rework': 'yes' if d.get('Rework') else ''})
    normal = [r for r in rows if not r['Rework']]
    total_cyl = sum(r['Cylinders'] for r in normal)
    summary = {
        'orders': len(normal),
        'avg_per_order': _mean([r['Cycle time per order (s)'] for r in normal]),
        'avg_per_cylinder': sum(r['Cycle time per order (s)'] for r in normal) / total_cyl if total_cyl else None,
    }
    return rows, summary


# ---------------------------------------------------------------- page

def _fmt(value, unit='', digits=1):
    return '-' if value is None else f"{value:.{digits}f}{unit}"


def _clock(moment):
    return moment.strftime('%H:%M:%S') if isinstance(moment, datetime.datetime) else '-'


def production_trajectory_page():
    st.title(":grey[Production trajectory]", help='''KPIs of the current game, calculated from the times
    recorded by the app: order arrival, release, Start/Finish at WS1 and WS2, quality decisions and dispatch.''')

    rows, s = order_kpis()
    q = quality_kpis()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("OTD", _fmt(s['otd'], ' %'), help="On-time orders ÷ delivered orders × 100%")
    c1.caption(f"{s['orders_on_time']} of {s['orders_delivered']} delivered orders on time")
    c2.metric("Avg lead time (arrival → dispatch)", _fmt(s['avg_lead_time_arrival'], ' min', 2))
    c3.metric("Avg lead time (release → dispatch)", _fmt(s['avg_lead_time_release'], ' min', 2))
    c4.metric("Accepted cylinders", q['accepted'], help="All cylinders approved by Quality Control, "
                                                        "including those approved after rework")
    c4.caption(f"FPY: {_fmt(q['fpy'], ' %')} ({q['first_pass']} of {q['inspected']} cylinders "
               f"approved the first time)")

    st.subheader("Orders – on-time delivery and lead time")
    if rows:
        table = pd.DataFrame([{
            'Order': r['Order'], 'Model': r['Model'], 'Cylinders': r['Cylinders'],
            'Arrival': _clock(r['Arrival']), 'Released': _clock(r['Released']), 'Due': _clock(r['Due']),
            'Delivered': _clock(r['Delivered']), 'Dispatched': r['Dispatched lines'],
            'Lead time from arrival (min)': _fmt(r['Lead time from arrival (min)'], digits=2),
            'Lead time from release (min)': _fmt(r['Lead time from release (min)'], digits=2),
            'Lateness (min)': _fmt(r['Lateness (min)'], digits=2),
            'On time': '-' if r['On time'] is None else ('yes' if r['On time'] else 'no'),
        } for r in rows])
        st.dataframe(table, hide_index=True, use_container_width=True)
    else:
        st.caption("No customer orders yet.")

    st.subheader("Cycle time per workstation")
    for station in ('WS1', 'WS2'):
        station_rows, cs = cycle_time_kpis(station)
        st.markdown(f"**{station}** – average per order: {_fmt(cs['avg_per_order'], ' s')} · "
                    f"average per cylinder: {_fmt(cs['avg_per_cylinder'], ' s')} · "
                    f"orders finished: {cs['orders']}")
        if station_rows:
            for r in station_rows:
                r['Start'], r['Finish'] = _clock(r['Start']), _clock(r['Finish'])
            st.dataframe(pd.DataFrame(station_rows), hide_index=True, use_container_width=True)
        else:
            st.caption(f"No orders finished at {station} yet.")
