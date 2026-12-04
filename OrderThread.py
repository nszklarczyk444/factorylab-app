from datetime import datetime
import datetime
import threading
import csv
from pathlib import Path
from pymongo import MongoClient
from Order import *
from KPIFunctions import record_order_arrival

keep_on_going_event = threading.Event()
file_path = Path('client_orders.csv').resolve()

client = MongoClient("mongodb://localhost:27017/")
db = client['local']
collection = db['ordersCollection']
collection2 = db['selectedOrders']
collection3 = db['qualityOrders']
collection4 = db['qualityApproved']
collection5 = db['qualityDisapproved']
collection6 = db['expeditionOrders']
collection7 = db['ordersConcluded']
collection8 = db['GenerateOrderTime']
collection9 = db['TimeOrderReleased']
collection10 = db['TimeProductionFinished']
collection11 = db['TimeExpeditionEnd']
collection12 = db['LeadTimeOrders']
collection13 = db['CumulativeOrdersFinished']
collection14 = db['PreSelectedOrders']
collection15 = db['ValueGenerateOrders']
collection16 = db['HighPriority']
collection17 = db['MediumPriority']
collection18 = db['GamePhaseConfig']
collection19 = db['LogisticsOrders']
collection20 = db['LogisticsOrdersProcess']
collection21 = db['AssemblyOrders']
collection22 = db['AssemblyOrdersProcess']
collection23 = db['SaveOrdersLogistics']
collection24 = db['GameStartStop']
collection25 = db['DelayedOrders']
collection26 = db['FlowProcessKPI']


def read_orders_from_csv(round_start):
    """Read orders from CSV and compute real timestamps from round_start.
    Returns a list of (Order, arrival_datetime) tuples. The CSV is never modified."""
    cursor = collection18.find()
    order_entries = []

    for document in cursor:
        # Round 1 releases whole orders exactly like Round 2 ("Game 1").
        if document['Game Phase'] in ("Game 1", "Round 1"):
            with file_path.open(mode='r') as file:
                csv_reader = csv.DictReader(file)
                for row in csv_reader:
                    arrival_secs = int(row['arrival_time'])
                    due_secs = int(row['due_time'])
                    arrival_dt = round_start + datetime.timedelta(seconds=arrival_secs)
                    due_dt = round_start + datetime.timedelta(seconds=due_secs)
                    delivery_date = due_dt.strftime('%H:%M') + ' h'
                    gap_secs = due_secs - arrival_secs
                    time_gap = f"{gap_secs // 3600:02d}:{(gap_secs % 3600) // 60:02d} h"
                    order_entries.append((Order(
                        str(row['number']),
                        row['order_line'],
                        int(row['reference']),
                        delivery_date,
                        time_gap,
                        row['description'],
                        row['model'],
                        int(row['quantity']),
                        row['color'],
                        row['dimensions']
                    ), arrival_dt))

            if not order_entries:
                return None

        elif document['Game Phase'] == "Game 2":
            with file_path.open(mode='r') as file:
                csv_reader = csv.DictReader(file)
                for row in csv_reader:
                    arrival_secs = int(row['arrival_time'])
                    due_secs = int(row['due_time'])
                    arrival_dt = round_start + datetime.timedelta(seconds=arrival_secs)
                    due_dt = round_start + datetime.timedelta(seconds=due_secs)
                    delivery_date = due_dt.strftime('%H:%M') + ' h'
                    gap_secs = due_secs - arrival_secs
                    time_gap = f"{gap_secs // 3600:02d}:{(gap_secs % 3600) // 60:02d} h"
                    for i in range(int(row['quantity'])):
                        picker = str(i + 1)
                        order_entries.append((Order(
                            str(picker + '/' + row['quantity']),
                            str(row['number'] + '.' + picker),
                            int(row['reference']),
                            delivery_date,
                            time_gap,
                            row['description'],
                            row['model'],
                            int(1),
                            row['color'],
                            row['dimensions']
                        ), arrival_dt))

        else:
            return None

        return order_entries


def run():
    round_start = datetime.datetime.now()
    try:
        i = 0

        collection.drop()
        collection2.drop()
        collection3.drop()
        collection4.drop()
        collection5.drop()
        collection6.drop()
        collection7.drop()
        collection8.drop()
        collection9.drop()
        collection10.drop()
        collection11.drop()
        collection12.drop()
        collection13.drop()
        collection14.drop()
        collection19.drop()
        collection20.drop()
        collection21.drop()
        collection22.drop()
        collection23.drop()
        collection25.drop()
        collection26.drop()
        db['qualityReworkTracking'].drop()
        for name in ('AssemblyFlow', 'StationCycleTimes', 'Round1Flow', 'OrderDueTimes', 'DispatchLog'):
            db[name].drop()

        order_entries = read_orders_from_csv(round_start)

        if order_entries is None:
            return

        row_count = 0

        while not keep_on_going_event.is_set():

            if row_count >= len(order_entries):
                semaphore()
                break

            # Group consecutive orders with the same reference into a batch
            current_ref = order_entries[row_count][0].reference
            addition = 0
            while (row_count + addition < len(order_entries) and
                   order_entries[row_count + addition][0].reference == current_ref):
                addition += 1

            batch = order_entries[row_count:row_count + addition]
            _, arrival_dt = batch[0]

            # Wait until the arrival time of this batch (interruptible by stop)
            wait_secs = (arrival_dt - datetime.datetime.now()).total_seconds()
            if wait_secs > 0:
                keep_on_going_event.wait(timeout=wait_secs)

            if keep_on_going_event.is_set():
                break

            for order, _ in batch:
                collection.insert_one(
                    {'number': order.number, 'order_line': order.order_line,
                     'reference': order.reference,
                     'delivery_date': order.delivery_date,
                     'time_gap': order.time_gap, 'description': order.description,
                     'model': order.model,
                     'quantity': order.quantity, 'color': order.color,
                     'dimensions': order.dimensions})

                cust_order_datetime = datetime.datetime.now()
                record_order_arrival(order, round_start, cust_order_datetime)
                date_cust_order = cust_order_datetime.date().strftime('%Y-%m-%d')
                time_cust_order = cust_order_datetime.time().strftime('%H:%M:%S')

                collection8.insert_one({
                    'Order Number': order.number,
                    'Generated Cust_Order': {
                        'Date': date_cust_order,
                        'Time': time_cust_order
                    }
                })

                print("Generated new Order with Id - ", i)

            i += 1
            row_count += addition

            if row_count >= len(order_entries):
                semaphore()

        keep_on_going = True

    except:
        print("Exception: out of thread.")


def semaphore():
    print("Semaphore called.")
    keep_on_going_event.set()
    print("Thread stopped.")


_order_thread = None


def start_thread():
    global _order_thread
    print("Starting thread...")
    # A game still generating orders must stop first, otherwise two threads create every order twice.
    if _order_thread is not None and _order_thread.is_alive():
        keep_on_going_event.set()
        _order_thread.join(timeout=5)
    keep_on_going_event.clear()
    thread_create_orders = threading.Thread(target=run, daemon=True)
    _order_thread = thread_create_orders
    Order.last_order_number = 0
    thread_create_orders.start()
