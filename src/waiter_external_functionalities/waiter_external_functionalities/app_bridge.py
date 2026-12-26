import heapq, math, os, time
import rclpy, yaml
from geometry_msgs.msg import PoseStamped
from nav2_simple_commander.robot_navigator import BasicNavigator, TaskResult
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import BatteryState
from std_msgs.msg import String
from supabase import create_client

TABLE_MAP = {'1': '3', '11': '17', '12': '3', 'T1': '3', 'T11': '17'}
PRIORITY = {'deliver': 1, 'take_order': 2, 'checkout': 3, 'navigate': 4, 'return': 5}
LOW_V, RESUME_V = 36.0, 40.0   # set RESUME_V to suit your battery
INTERACTION_TIMEOUT = 180      # max seconds to wait at the table

db = create_client(os.environ['SUPABASE_URL'], os.environ['SUPABASE_KEY'])
ROBOT_ID = os.environ['ROBOT_ID']
low_since, need_charge = None, False
interaction_done = False


def on_battery(msg):
    global low_since, need_charge
    v = msg.voltage
    if v >= RESUME_V:
        need_charge, low_since = False, None
    elif 0 < v <= LOW_V:
        low_since = low_since or time.time()
        if time.time() - low_since > 10:
            need_charge = True
    else:
        low_since = None


def on_interaction_done(msg):
    global interaction_done
    interaction_done = True


def go(nav, p):
    pose = PoseStamped()
    pose.header.frame_id = 'map'
    pose.header.stamp = nav.get_clock().now().to_msg()
    pose.pose.position.x, pose.pose.position.y = float(p['x']), float(p['y'])
    pose.pose.orientation.z = math.sin(float(p['yaw']) / 2)
    pose.pose.orientation.w = math.cos(float(p['yaw']) / 2)
    if not nav.goToPose(pose):
        return False
    while not nav.isTaskComplete():
        pass
    return nav.getResult() == TaskResult.SUCCEEDED


def go_table(nav, table):
    return any(go(nav, p) for p in table['serving_points'])


def pause(nav, seconds=10):   # replace with a load sensor later
    end = time.time() + seconds
    while time.time() < end:
        rclpy.spin_once(nav, timeout_sec=0.5)


def update(task_id, status):
    res = db.table('robot_tasks').update({'status': status}).eq('id', task_id).execute()
    if not res.data:
        raise RuntimeError('Task update blocked, check Supabase RLS policies')


def next_task():
    rows = db.table('robot_tasks').select('*, tables(table_number), orders(status)') \
        .eq('robot_id', ROBOT_ID).eq('status', 'queued').execute().data
    queue = [(PRIORITY.get(r['task_type'], 9), r['created_at'], r['id'], r) for r in rows]
    heapq.heapify(queue)
    return heapq.heappop(queue)[3] if queue else None


def wait_for_food(nav, task_id, timeout=300):
    end = time.time() + timeout
    while time.time() < end:
        row = db.table('robot_tasks').select('food_loaded').eq('id', task_id).single().execute().data
        if row['food_loaded']:
            return True
        pause(nav, 1)
    return False


def wait_for_interaction(nav):
    end = time.time() + INTERACTION_TIMEOUT
    while time.time() < end and not interaction_done:
        pause(nav, 1)
    return interaction_done


def run(nav, task, places, mode_pub):
    global interaction_done
    if (task.get('orders') or {}).get('status') == 'cancelled':
        return False
    number = task['tables']['table_number']
    table = places['tables'][TABLE_MAP[number]]
    log = nav.get_logger()

    if task['task_type'] == 'deliver':
        log.info('Going to kitchen')
        if not go(nav, places['kitchen']):
            return False
        log.info('Waiting for Food Loaded')
        if not wait_for_food(nav, task['id']):
            return False
        pause(nav)            # after loading
        log.info(f'Delivering to {number}')
        if not go_table(nav, table):
            return False
        pause(nav)            # customer takes the food
        db.table('orders').update({'status': 'delivered'}).eq('id', task['order_id']).execute()
        return True

    log.info(f'Going to {number}')
    if not go_table(nav, table):
        return False
    if task['task_type'] == 'take_order':
        interaction_done = False
        mode_pub.publish(String(data=f"{task['interaction_mode']},{number},{task['session_id']}"))
        log.info('Waiting for /interaction_done')
        return wait_for_interaction(nav)
    return True


def main():
    rclpy.init()
    nav = BasicNavigator()
    nav.create_subscription(BatteryState, '/battery_state', on_battery, qos_profile_sensor_data)
    nav.create_subscription(String, '/interaction_done', on_interaction_done, 10)
    mode_pub = nav.create_publisher(String, '/start_interaction', 10)
    with open(os.environ.get('TABLES_YAML', 'tables.yaml')) as f:
        places = yaml.safe_load(f)
    places['tables'] = {str(k): v for k, v in places['tables'].items()}
    docked = False
    nav.get_logger().info('app_bridge ready')

    while rclpy.ok():
        pause(nav, 1)
        try:
            if need_charge:
                if not docked:
                    nav.get_logger().info('Low battery, going to dock')
                    docked = go(nav, places['dock'])
                continue
            task = next_task()
            if not task:
                continue
            docked = False
            nav.get_logger().info(f"Task: {task['task_type']}")
            update(task['id'], 'in_progress')
            ok = False
            try:
                ok = run(nav, task, places, mode_pub)
            finally:
                update(task['id'], 'done' if ok else 'failed')
                nav.get_logger().info('done' if ok else 'failed')
        except Exception as e:
            nav.get_logger().error(repr(e))


if __name__ == '__main__':
    main()
