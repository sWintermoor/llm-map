"""
Setup:
    pip install protobuf

Ports:
    10020  grSim -> here  (Vision, Multicast 224.5.23.2)
    20011  here -> grSim  (Commands)
    10003  (Extern) GameController -> here
"""

import math
import socket
import struct
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

try:
    import grSim_Packet_pb2
    import ssl_vision_wrapper_pb2
    import ssl_gc_referee_message_pb2
except ImportError:
    print("Proto-Files are missing:")
    print("  protoc -I src/proto --python_out=clients/python src/proto/*.proto")
    sys.exit(1)

GRSIM_IP      = "127.0.0.1"
CMD_PORT      = 20011
VISION_IP     = "224.5.23.2"
VISION_PORT   = 10020
REFEREE_IP    = "224.5.23.1"
REFEREE_PORT  = 10003  # 11003 for Sumatra inter GC and 10003 for standalone GC

KICK_SPEED = 5.0   # m/s
KICK_DIST  = 120.0 # mm


# ---------------------------------------------------------------------------
# Networking
# ---------------------------------------------------------------------------

def create_referee_socket() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("", REFEREE_PORT))
    mreq = struct.pack("4sl", socket.inet_aton(REFEREE_IP), socket.INADDR_ANY)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    sock.setblocking(False)
    return sock


def create_vision_socket() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("", VISION_PORT))
    mreq = struct.pack("4sl", socket.inet_aton(VISION_IP), socket.INADDR_ANY)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    return sock


def send_command(vx: float, vy: float, w: float, yellow: bool,
                 kick: float = 0.0, chip: float = 0.0,
                 spinner: bool = False, robot_id: int = 0):
    packet = grSim_Packet_pb2.grSim_Packet()
    packet.commands.isteamyellow = yellow
    packet.commands.timestamp = 0.0
    cmd = packet.commands.robot_commands.add()
    cmd.id          = robot_id
    cmd.wheelsspeed = False
    cmd.veltangent  = vx
    cmd.velnormal   = vy
    cmd.velangular  = w
    cmd.kickspeedx  = kick
    cmd.kickspeedz  = chip
    cmd.spinner     = spinner
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(packet.SerializeToString(), (GRSIM_IP, CMD_PORT))


# ---------------------------------------------------------------------------
# State – seperated for Blue and Yellow
# ---------------------------------------------------------------------------

# Start positions after goal (robot_id -> (x, y)) in mm
BLUE_START_POSITIONS = {
    0: (-500.0,    0.0),
    1: (-1500.0,   500.0),
    2: (-1500.0,  -500.0),
    3: (-500.0,   1000.0),
}

YELLOW_START_POSITIONS = {
    0: (500.0,    0.0),
    1: (1500.0,  -500.0),
    2: (1500.0,   500.0),
    3: (500.0,  -1000.0),
}

_state = {
    "ball":           None,
    "blue":           {},
    "yellow":         {},
    "field_length":   9000,
    "field_width":    6000,
    "blue_phase":     "play",
    "yellow_phase":   "play",
    "gc_command":     "HALT",
}

# GameController-orders where the robots are allowed to drive
RUNNING_COMMANDS = {"FORCE_START", "NORMAL_START",
                    "DIRECT_FREE_BLUE", "INDIRECT_FREE_BLUE", "BALL_PLACEMENT_BLUE",
                    "DIRECT_FREE_YELLOW", "INDIRECT_FREE_YELLOW", "BALL_PLACEMENT_YELLOW"}


def update_state(frame):
    if frame.balls:
        _state["ball"] = frame.balls[0]
    for r in frame.robots_blue:
        _state["blue"][r.robot_id] = r
    for r in frame.robots_yellow:
        _state["yellow"][r.robot_id] = r


def update_geometry(geometry):
    _state["field_length"] = geometry.field.field_length
    _state["field_width"]  = geometry.field.field_width


def replace_ball(x: float = 0.0, y: float = 0.0, vx: float = 0.0, vy: float = 0.0):
    "Teleports the ball to (x, y) with optional speed."
    packet = grSim_Packet_pb2.grSim_Packet()
    ball_rep = packet.replacement.ball
    ball_rep.x  = x / 1000.0   # grSim replace uses meter, not mm
    ball_rep.y  = y / 1000.0
    ball_rep.vx = vx
    ball_rep.vy = vy
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(packet.SerializeToString(), (GRSIM_IP, CMD_PORT))


def check_goal():
    """Detects goal when ball crosses the goalline."""
    ball = _state["ball"]
    if ball is None:
        return
    half = _state["field_length"] / 2
    if abs(ball.x) > half and _state["blue_phase"] == "play":
        team = "Blue" if ball.x > 0 else "Yellow"
        print(f"Goal for {team}! Ball will be put back.")
        replace_ball(0.0, 0.0)
        _state["blue_phase"] = "return"
        _state["yellow_phase"] = "return"


def move_to_position(robot, target_x: float, target_y: float):
    """Drives a robot to a goal position. Returns (vx, vy, w, kick)."""
    if robot is None:
        return 0.0, 0.0, 0.0, 0.0

    heading = robot.orientation if robot.HasField("orientation") else 0.0
    dx   = target_x - robot.x
    dy   = target_y - robot.y
    dist = math.hypot(dx, dy)

    if dist < 80.0:
        return 0.0, 0.0, 0.0, 0.0

    angle  = math.atan2(dy, dx)
    diff   = math.atan2(math.sin(angle - heading), math.cos(angle - heading))
    speed  = min(dist * 0.002, 2.0)
    return (speed * math.cos(diff), speed * math.sin(diff), 4.0 * diff, 0.0)


def all_at_start(team_key: str) -> bool:
    """True when every robot of the team reaches their start position."""
    positions = BLUE_START_POSITIONS if team_key == "blue" else YELLOW_START_POSITIONS
    for robot_id, robot in _state[team_key].items():
        tx, ty = positions.get(robot_id, (0.0, 0.0))
        if math.hypot(robot.x - tx, robot.y - ty) > 80.0:
            return False
    return True


# ---------------------------------------------------------------------------
# Behavior
# ---------------------------------------------------------------------------

APPROACH_DIST = 200.0  # mm – distance behind the ball when driving off

def decide_blue(robot_id: int = 0):
    """Blue attacks the right goal (positive x-site)."""
    goal_x = _state["field_length"] / 2
    return _shoot_at_goal(_state["blue"].get(robot_id), _state["ball"],
                          goal_x=goal_x, goal_y=0.0)


def decide_yellow(robot_id: int = 0):
    """Yellow attacks the left goal (negative x-site)."""
    goal_x = -_state["field_length"] / 2
    return _shoot_at_goal(_state["yellow"].get(robot_id), _state["ball"],
                          goal_x=goal_x, goal_y=0.0)


def _shoot_at_goal(robot, ball, goal_x: float, goal_y: float):
    """
    The robot positions itself behind the ball (on the line ball→goal)
    and kicks once it's aligned.
    Returns (vx, vy, w, kick).
    """
    if ball is None or robot is None:
        return 0.0, 0.0, 0.0, 0.0

    heading = robot.orientation if robot.HasField("orientation") else 0.0

    # angle ball → goal
    angle_to_goal = math.atan2(goal_y - ball.y, goal_x - ball.x)

    # Starting point: behind the ball (opposite the direction of the goal)
    approach_x = ball.x - math.cos(angle_to_goal) * APPROACH_DIST
    approach_y = ball.y - math.sin(angle_to_goal) * APPROACH_DIST

    dx_to_approach = approach_x - robot.x
    dy_to_approach = approach_y - robot.y
    dist_to_approach = math.hypot(dx_to_approach, dy_to_approach)

    dist_to_ball = math.hypot(ball.x - robot.x, ball.y - robot.y)

    # Orientation towards the goal
    angle_diff = math.atan2(math.sin(angle_to_goal - heading),
                            math.cos(angle_to_goal - heading))
    w = 4.0 * angle_diff

    # The robot is close to the ball and points towards the goal → kick
    if dist_to_ball < KICK_DIST and abs(angle_diff) < 0.2:
        return 0.0, 0.0, w, KICK_SPEED

    # Robot is close enough to the approach point → drive directly to the ball
    if dist_to_approach < 80.0:
        angle_to_ball = math.atan2(ball.y - robot.y, ball.x - robot.x)
        diff = math.atan2(math.sin(angle_to_ball - heading),
                          math.cos(angle_to_ball - heading))
        w = 4.0 * diff
        speed = min(dist_to_ball * 0.003, 1.5)
        return (speed * math.cos(diff), speed * math.sin(diff), w, 0.0)

    # Drive to the starting point
    angle_to_approach = math.atan2(dy_to_approach, dx_to_approach)
    diff = math.atan2(math.sin(angle_to_approach - heading),
                      math.cos(angle_to_approach - heading))
    w = 4.0 * diff
    speed = min(dist_to_approach * 0.002, 2.0)
    return (speed * math.cos(diff), speed * math.sin(diff), w, 0.0)


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def main():
    vision_sock   = create_vision_socket()
    referee_sock  = create_referee_socket()
    print(f"Vision:  {VISION_IP}:{VISION_PORT}")
    print(f"Referee: {REFEREE_IP}:{REFEREE_PORT}")
    print(f"Befehle: {GRSIM_IP}:{CMD_PORT}")
    print("Strg+C for ending\n")
    frame_count = 0


    try:
        while True:
            # Referee-News (non-blocking)
            try:
                ref_data, _ = referee_sock.recvfrom(65536)
                ref = ssl_gc_referee_message_pb2.Referee()
                ref.ParseFromString(ref_data)
                cmd_name = ssl_gc_referee_message_pb2.Referee.Command.Name(ref.command)
                if cmd_name != _state["gc_command"]:
                    print(f"GameController: {cmd_name}")
                    _state["gc_command"] = cmd_name
            except BlockingIOError:
                pass
            except Exception as e:
                print(f"Referee Fehler: {e}")

            # Vision
            data, _ = vision_sock.recvfrom(65536)
            wrapper = ssl_vision_wrapper_pb2.SSL_WrapperPacket()
            wrapper.ParseFromString(data)

            if wrapper.HasField("geometry"):
                update_geometry(wrapper.geometry)

            if not wrapper.HasField("detection"):
                continue

            update_state(wrapper.detection)
            check_goal()

            frame_count += 1
            if frame_count % 120 == 0:
                ball = _state["ball"]
                b = _state["blue"].get(0)
                print(f"[{frame_count}] GC={_state['gc_command']} | "
                      f"Ball={f'({ball.x:.0f},{ball.y:.0f})' if ball else 'n/a'} | "
                      f"Blue#0={f'({b.x:.0f},{b.y:.0f})' if b else 'n/a'}")

            # When HALT: immediate stop both teams
            if _state["gc_command"] == "HALT":
                send_command(0.0, 0.0, 0.0, yellow=False, robot_id=0)
                send_command(0.0, 0.0, 0.0, yellow=True,  robot_id=0)
                continue

            # Only drive when GC allows it
            if _state["gc_command"] not in RUNNING_COMMANDS:
                continue

            # Blue
            if _state["blue_phase"] == "return":
                tx, ty = BLUE_START_POSITIONS.get(0, (0.0, 0.0))
                vx, vy, w, kick = move_to_position(_state["blue"].get(0), tx, ty)
                send_command(vx, vy, w, yellow=False, kick=kick, robot_id=0)
                if all_at_start("blue"):
                    print("Blue back at start.")
                    _state["blue_phase"] = "play"
            else:
                vx, vy, w, kick = decide_blue(robot_id=0)
                send_command(vx, vy, w, yellow=False, kick=kick, robot_id=0)

            # Yellow
            if _state["yellow_phase"] == "return":
                tx, ty = YELLOW_START_POSITIONS.get(0, (0.0, 0.0))
                vx, vy, w, kick = move_to_position(_state["yellow"].get(0), tx, ty)
                send_command(vx, vy, w, yellow=True, kick=kick, robot_id=0)
                if all_at_start("yellow"):
                    print("Yellow back at start.")
                    _state["yellow_phase"] = "play"
            else:
                vx, vy, w, kick = decide_yellow(robot_id=0)
                send_command(vx, vy, w, yellow=True, kick=kick, robot_id=0)

    except KeyboardInterrupt:
        print("\nBeendet.")
    finally:
        vision_sock.close()
        referee_sock.close()


if __name__ == "__main__":
    main()
