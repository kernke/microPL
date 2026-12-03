import numpy as np
import serial
import time
import re
import threading


class PriorFocusController:
    """
    Prior Scientific OptiScan ES10ZE focus controller.

    Serial: COM3, 9600 baud, 8N1
    Position commands: controller steps
    Physical position: micrometers
    """

    def __init__(
        self,app,
        port="COM3",
        baudrate=9600,
        timeout=1,
        resolution_um_per_step=0.002
    ):
        self.app = app
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.resolution_um_per_step = resolution_um_per_step

        self.ser = None
        self.lock = threading.Lock()
        self.connected=False
        self.zpos=0
        self.zpos_set=0
    # ---------------------------------
    # CONNECTION
    # ---------------------------------

    def connect_button_func(self):
        if not self.connected:
            self.connect()
        else:
            self.close()
            

    def connect(self):
        if self.ser is not None and self.ser.is_open:
            return

        self.ser = serial.Serial(
            port=self.port,
            baudrate=self.baudrate,
            bytesize=8,
            parity="N",
            stopbits=1,
            timeout=0.1
        )

        time.sleep(0.5)
        self.ser.reset_input_buffer()

        self.app.add_log("Z-Stage connected")
        self.connected=True
        self.app.stage.btn_z.setText("Z Disconnect")
        print(f"Connected to Prior ES10ZE on {self.port}")

        self.zpos = self.get_position_um()
        self.zpos_set = np.copy(self.zpos)
        self.app.stage.widgetz.setText(str(self.zpos))

    def close(self):
        if self.ser is not None and self.ser.is_open:
            self.ser.close()
            self.connected=False
            self.app.add_log("Z-Stage disconnected")
            self.app.stage.btn_z.setText("Z Connect")
            print("Prior controller disconnected.")


    def stage_update_z(self,s):
        if s:
            try:
               itsanumber=np.double(s)
               itsanumber=True
            except:
                itsanumber=False
            if itsanumber:
                self.zpos_set=np.double(s)
                self.app.stage.widgetz.setStyleSheet("background-color: lightGray;color: red")


    # ---------------------------------
    # SERIAL COMMUNICATION
    # ---------------------------------

    def send_command(self, command, wait_s=0.15):
        if self.ser is None or not self.ser.is_open:
            raise ConnectionError("Controller not connected.")

        with self.lock:
            self.ser.reset_input_buffer()

            self.ser.write((command + "\r").encode("ascii"))
            self.ser.flush()

            time.sleep(wait_s)

            response = bytearray()
            last_data = time.monotonic()

            while time.monotonic() - last_data < 0.15:
                data = self.ser.read(self.ser.in_waiting or 1)

                if data:
                    response.extend(data)
                    last_data = time.monotonic()

            return response.decode(
                "ascii", errors="replace"
            ).strip()

    @staticmethod
    def _parse_number(response):
        match = re.search(
            r"[-+]?\d+(?:\.\d+)?",
            response
        )

        if match is None:
            raise ValueError(
                f"Could not parse numerical response: {response}"
            )

        return float(match.group())

    # ---------------------------------
    # INFORMATION
    # ---------------------------------

    def get_information(self):
        return self.send_command("?")

    def get_version(self):
        return self.send_command("DATE")

    def get_focus_configuration(self):
        return self.send_command("FOCUS")

    def get_resolution(self):
        return self._parse_number(
            self.send_command("RES,Z")
        )

    def get_status(self):
        return int(self._parse_number(
            self.send_command("$")
        ))

    # ---------------------------------
    # POSITION
    # ---------------------------------

    def get_position(self):
        """Return absolute position in controller steps."""
        return self._parse_number(
            self.send_command("PZ")
        )

    def get_position_um(self):
        """Return position in micrometers."""
        return (
            self.get_position()
            * self.resolution_um_per_step
        )

    # ---------------------------------
    # MOVEMENT IN CONTROLLER STEPS
    # ---------------------------------

    def move_to(self, position_steps):
        """Move to absolute position in controller steps."""
        position_steps = int(round(position_steps))

        response = self.send_command(
            f"V,{position_steps}"
        )

        print(f"Moving to absolute position: {position_steps} steps")
        return response

    def move_relative(self, distance_steps):
        """Relative movement. Positive = up, negative = down."""

        distance_steps = int(round(distance_steps))

        if distance_steps == 0:
            return

        if distance_steps > 0:
            command = f"U,{distance_steps}"
        else:
            command = f"D,{abs(distance_steps)}"

        response = self.send_command(command)

        print(f"Relative movement: {distance_steps} steps")
        return response

    # ---------------------------------
    # MOVEMENT IN MICROMETERS
    # ---------------------------------

    def move_to_um(self, position_um):
        """Absolute movement in micrometers."""

        steps = round(
            position_um / self.resolution_um_per_step
        )

        return self.move_to(steps)

    def move_relative_um(self, distance_um):
        """Relative movement in micrometers."""

        steps = round(
            distance_um / self.resolution_um_per_step
        )

        return self.move_relative(steps)

    # ---------------------------------
    # WAIT
    # ---------------------------------

    def wait_until_stopped(
        self,
        poll_interval_s=0.1,
        timeout_s=120
    ):
        start = time.monotonic()

        while time.monotonic() - start < timeout_s:

            status = self.get_status()

            if status == 0:
                print("Focus movement finished.")
                return True

            time.sleep(poll_interval_s)

        raise TimeoutError(
            "Focus movement timeout."
        )

    # ---------------------------------
    # STOP
    # ---------------------------------

    def stop(self):
        response = self.send_command("I")
        print("Focus stop command sent.")
        return response

    # ---------------------------------
    # SPEED
    # ---------------------------------

    def get_speed(self):
        return self._parse_number(
            self.send_command("SMZ")
        )

    def set_speed(self, speed):
        if not 1 <= speed <= 100:
            raise ValueError("Speed must be between 1 and 100.")

        return self.send_command(f"SMZ,{int(speed)}")

    # ---------------------------------
    # ACCELERATION
    # ---------------------------------

    def get_acceleration(self):
        return self._parse_number(
            self.send_command("SAZ")
        )

    def set_acceleration(self, acceleration):
        if not 4 <= acceleration <= 100:
            raise ValueError(
                "Acceleration must be between 4 and 100."
            )

        return self.send_command(
            f"SAZ,{int(acceleration)}"
        )


    def move_to_um_and_verify(
        self,
        target_um,
        tolerance_um=0.1,
        timeout_s=120
    ):
        print(f"Target position: {target_um:.3f} um")

        self.move_to_um(target_um)

        self.wait_until_stopped(timeout_s=timeout_s)

        actual_um = self.get_position_um()
        error_um = actual_um - target_um

        print(f"Actual position: {actual_um:.3f} um")
        print(f"Position error: {error_um:+.3f} um")

        if abs(error_um) <= tolerance_um:
            print("Position within tolerance.")
            return True

        print("WARNING: Position outside tolerance.")
        return False