
import subprocess #It allows Python to start another program.
import sys
import time
from pathlib import Path
from datetime import datetime


# Get the folder containing this Python file
PROJECT_DIR = Path(__file__).resolve().parent

# Baseline test settings
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 9999

NUMBER_OF_CLIENTS = 4
NUMBER_OF_COMMANDS = 50

CLIENT_ROUNDS = 5
CLIENT_INTERVAL = 0.2
CLIENT_LISTEN_TIME = 90

SERVER_TIMEOUT = 180


def start_process(command, log_path):
    """
    Start a Python process and save its terminal output in a log file.
    """
    log_file = open(log_path, "w", encoding="utf-8")

    process = subprocess.Popen(
        command,
        cwd=PROJECT_DIR,
        stdout=log_file,
        stderr=subprocess.STDOUT
    )

    return process, log_file


def stop_process(process):
    """
    Stop a process if it is still running.
    """
    if process.poll() is None:
        process.terminate()

        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main():

    # Create a separate folder for this test run
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = PROJECT_DIR / "results" / f"baseline_{timestamp}"

    client_log_dir = run_dir / "client_logs"

    run_dir.mkdir(parents=True, exist_ok=True)
    client_log_dir.mkdir(parents=True, exist_ok=True)

    processes = []
    log_files = []

    try:
        print("===================================")
        print("       CDDAP BASELINE TEST")
        print("===================================")

        # ---------------------------------
        # 1. Start the server
        # ---------------------------------

        print("\nStarting server...")

        server_command = [
            sys.executable,
            "server.py",
            "--host", "0.0.0.0",
            "--port", str(SERVER_PORT),
            "--clients", str(NUMBER_OF_CLIENTS),
            "--commands", str(NUMBER_OF_COMMANDS),
            "--out-root", str(run_dir),
            "--label", "baseline"
        ]

        server_process, server_log = start_process(
            server_command,
            run_dir / "server_console.log"
        )

        processes.append(server_process)
        log_files.append(server_log)

        # Give the server time to start
        time.sleep(1)

        if server_process.poll() is not None:
            raise RuntimeError(
                "Server stopped unexpectedly. Check server_console.log."
            )

        print("Server started successfully.")

        # ---------------------------------
        # 2. Start four clients
        # ---------------------------------

        for client_id in range(1, NUMBER_OF_CLIENTS + 1):

            print(f"Starting client {client_id}...")

            client_command = [
                sys.executable,
                "client.py",
                "--host", SERVER_HOST,
                "--port", str(SERVER_PORT),
                "--client-id", str(client_id),
                "--rounds", str(CLIENT_ROUNDS),
                "--interval", str(CLIENT_INTERVAL),
                "--listen", str(CLIENT_LISTEN_TIME),
                "--log-dir", str(client_log_dir)
            ]

            client_process, client_log = start_process(
                client_command,
                run_dir / f"client_{client_id}_console.log"
            )

            processes.append(client_process)
            log_files.append(client_log)

            time.sleep(0.5)

        print("\nAll four clients have been started.")

        # ---------------------------------
        # 3. Wait for the server to finish
        # ---------------------------------

        print("\nWaiting for the server to complete the baseline test...")

        return_code = server_process.wait(timeout=SERVER_TIMEOUT)

        if return_code == 0:
            print("\nServer completed the baseline test successfully.")
        else:
            print(f"\nServer exited with error code {return_code}.")
            print("Check server_console.log for details.")

        # ---------------------------------
        # 4. Stop remaining client processes
        # ---------------------------------

    except subprocess.TimeoutExpired:
        print("\nError: Server took too long to finish.")

    except Exception as error:
        print(f"\nError: {error}")

    finally:
        print("\nStopping remaining processes...")

        for process in reversed(processes):
            stop_process(process)

        for log_file in log_files:
            log_file.close()

        print("\nBaseline test finished.")
        print(f"Results saved in:\n{run_dir}")


if __name__ == "__main__":
    main()
