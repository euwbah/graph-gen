import psutil
import socket

def find_tinymist_preview_port():
    """
    Find port number of opened typst preview websocket.
    """

    listening_ports = []
    # Iterate over all network connections
    for conn in psutil.net_connections(kind='inet'):
        # Filter for ports in the 'LISTEN' state
        if conn.status == psutil.CONN_LISTEN:
            port = conn.laddr.port
            pid = conn.pid
            # specific to 0.0.0.0 (all interfaces) or 127.0.0.1 (localhost)
            exe_path = psutil.Process(pid).exe()
            if exe_path.endswith("tinymist.exe"):
                listening_ports.append(port)

    if len(listening_ports) == 0:
        print("No typst preview websocket found. Is typst document preview open?")
        return None

    if len(listening_ports) > 1:
        print("WARN: Multiple typst preview websockets found. Using the first one.")

    return listening_ports[0]


if __name__ == "__main__":
    print(f"Found tinymist.exe listening on port {find_tinymist_preview_port()}")
