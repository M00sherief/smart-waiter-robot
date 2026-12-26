#!/usr/bin/env python3
"""Usage: python3 fake_app.py <table 1 or 11> <deliver|take_order|navigate>"""
import sys
from unittest.mock import MagicMock

from waiter_external_functionalities import app_bridge as bridge

table, task_type = sys.argv[1], sys.argv[2]
queue = [{'id': 'test', 'task_type': task_type, 'order_id': 'test',
          'tables': {'table_number': table}, 'orders': {'status': 'ready'},
          'interaction_mode': 'voice', 'session_id': 'test'}]


def fake_food(nav, task_id, timeout=300):
    bridge.pause(nav, 5)   # pretend the kitchen takes 5 s to load
    return True


bridge.db = MagicMock()    # nothing is sent to Supabase
bridge.next_task = lambda: queue.pop(0) if queue else None
bridge.update = lambda task_id, status: print('TASK STATUS:', status)
bridge.wait_for_food = fake_food
bridge.main()
