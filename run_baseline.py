
import subprocess
import sys
import time
from pathlib import Path


# Project folders
PROJECT_DIR = Path(__file__).resolve().parent
RESULTS_DIR = PROJECT_DIR / "results"
BASELINE_DIR = RESULTS_DIR / "baseline"

# Baseline test settings
NUMBER_OF_CLIENTS = 4
TEST_DURATION = 30  # seconds
STARTUP_DELAY = 1   # seconds between starting clients


def start_process(command, log_file):
    """
    Start a process and save its output in a log file.
    """
    output_file = open(log_file, "w", encoding="utf-8")

    process = subprocess.Popen(
        command,
        cwd=PROJECT_DIR,
        stdout=output_file,
        stderr=subprocess.STDOUT,
        text=True
    )

    return process, output_file


def main():
    # Create the results folders if they do not exist
    BASELINE_DIR.mkdir(parents=True, exist_ok=True)

    processes = []
    log_files = []

    try:
        print("Starting CDDAP baseline test...")

        # 1. Start the server
        print("Starting server...")

        server_command = [
            sys.executable,
            "server.py"
        ]

        server_process, server_log = start_process(
            server_command,
            BASELINE_DIR / "server.log"
        )

        processes.append(server_process)
        log_files.append(server_log)

        # Give the server time to start
        time.sleep(2)

        if server_process.poll() is not None:
            raise RuntimeError(
                "The server stopped unexpectedly. Check server.log."
            )

        # 2. Start the clients
        for client_id in range(1, NUMBER_OF_CLIENTS + 1):
            print(f"Starting client {client_id}...")

            client_command = [
                sys.executable,
                "client.py",
                "--client-id",
                str(client_id)
            ]

            client_process, client_log = start_process(
                client_command,
                BASELINE_DIR / f"client_{client_id}.log"
            )

            processes.append(client_process)
            log_files.append(client_log)

            time.sleep(STARTUP_DELAY)

        # 3. Let the test run
        print(f"\nAll processes started.")
        print(f"Running baseline test for {TEST_DURATION} seconds...")

        time.sleep(TEST_DURATION)

        print("\nBaseline test finished.")

    except Exception as error:
        print(f"\nError: {error}")

    finally:
        # 4. Stop all processes
        print("\nStopping processes...")

        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()

        # Wait for processes to stop
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

        # Close log files
        for log_file in log_files:
            log_file.close()

        print(f"Logs saved in: {BASELINE_DIR}")


if __name__ == "__main__":
    main()
