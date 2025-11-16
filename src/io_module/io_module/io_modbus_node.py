import rclpy
from rclpy.node import Node
from std_msgs.msg import Bool, Int32MultiArray  # Bool 控制单通道，Int32MultiArray 发布多通道状态
from pymodbus.client import ModbusSerialClient as ModbusClient
from pymodbus.payload import BinaryPayloadDecoder
from pymodbus.constants import Endian
import time
import threading

class IoModbusNode(Node):
    def __init__(self):
        super().__init__("io_modbus_node")
        self.declare_parameter("port", "/dev/ttyS4")
        self.declare_parameter("baudrate", 38400)
        self.declare_parameter("bytesize", 8)
        self.declare_parameter("parity", "N")
        self.declare_parameter("stopbits", 1)
        self.declare_parameter("timeout", 1.0)
        self.declare_parameter("slave_id", 1)
        self.declare_parameter("input_channel_count", 8)
        self.declare_parameter("method", "rtu")
        port = self.get_parameter("port").value
        baudrate = self.get_parameter("baudrate").value
        bytesize = self.get_parameter("bytesize").value
        parity_raw = self.get_parameter("parity").value
        stopbits = self.get_parameter("stopbits").value
        timeout = float(self.get_parameter("timeout").value)
        self.slave_id = self.get_parameter("slave_id").value
        self.input_channel_count = self.get_parameter("input_channel_count").value
        method = str(self.get_parameter("method").value).lower()
        p = str(parity_raw).strip().upper()
        parity = "N" if p in ("N", "NONE") else ("E" if p in ("E", "EVEN") else ("O" if p in ("O", "ODD") else "N"))
        self.client = ModbusClient(
            method=method,
            port=port,
            baudrate=baudrate,
            bytesize=bytesize,
            parity=parity,
            stopbits=stopbits,
            timeout=timeout
        )
        self.get_logger().info(f"Modbus 配置: port={port}, baudrate={baudrate}, parity={parity}, stopbits={stopbits}, bytesize={bytesize}, timeout={timeout}, slave_id={self.slave_id}, method={method}")
        # 2. 连接 Modbus 设备
        self.connection = self.client.connect()
        if self.connection:
            self.get_logger().info("IO 模块 Modbus 连接成功！")
        else:
            self.get_logger().error("IO 模块 Modbus 连接失败，请检查接线与端口！")
            return

        # 3. ROS2 订阅器：接收输出控制指令（例如控制通道 1 继电器）
        # 话题名：/io_module/output_control，消息类型：Int32MultiArray（[通道号, 状态：0=关，1=开]）
        self.output_sub = self.create_subscription(
            Int32MultiArray,
            "/io_module/output_control",
            self.output_control_callback,
            10
        )

        # 4. ROS2 发布器：发布输入通道状态（通道 1-8 为例，可扩展至 48 路）
        # 话题名：/io_module/input_status，消息类型：Int32MultiArray（[通道1状态, 通道2状态, ...]）
        self.input_pub = self.create_publisher(
            Int32MultiArray,
            "/io_module/input_status",
            10
        )

        # 5. 定时器：周期性读取输入状态（100ms 一次，可调整）
        self.timer = self.create_timer(0.1, self.read_input_status)

        self.get_logger().info(f"输入通道数：{self.input_channel_count}")
        self.read_lock = threading.Lock()

    def output_control_callback(self, msg):
        """
        订阅回调：控制输出通道（继电器/晶体管），基于文档线圈寄存器定义 🔶1-111
        msg.data 格式：[channel, status]，channel=1~48，status=0（关）/1（开）
        """
        if len(msg.data) != 2:
            self.get_logger().warning("控制指令格式错误！需为 [通道号, 状态]")
            return
        
        channel = msg.data[0]
        status = msg.data[1]

        # 校验通道号与状态合法性（文档通道 1-48 🔶1-22）
        if not (1 <= channel <= 48):
            self.get_logger().warning(f"通道号非法！需为 1-48，当前：{channel}")
            return
        if status not in [0, 1]:
            self.get_logger().warning(f"状态非法！需为 0（关）或 1（开），当前：{status}")
            return

        # 线圈寄存器地址：通道 N 对应地址 N-1（文档 0000H 对应通道 1 🔶1-111）
        register_addr = channel - 1
        # 发送 Modbus 指令：写单个线圈（功能码 05H，文档 🔶1-50 支持指令）
        result = self.client.write_coil(register_addr, status, unit=self.slave_id)

        # 结果判断
        if not result.isError():
            self.get_logger().info(f"通道 {channel} 控制成功！状态：{status}（0=关，1=开）")
        else:
            self.get_logger().error(f"通道 {channel} 控制失败！错误码：{result}")

    def read_input_status(self):
        """
        周期性读取输入通道状态，基于文档离散输入寄存器定义 🔶1-114
        读取后通过 ROS2 话题发布
        """
        if not self.read_lock.acquire(blocking=False):
            return
        try:
            if not self.connection:
                self.get_logger().error("Modbus 已断开，无法读取输入状态！")
                return

            start_addr = 0
            # self.get_logger().info("尝试读取离散输入 (FC=02, addr=0)...")
            result = self.client.read_discrete_inputs(
                start_addr, count=self.input_channel_count, unit=self.slave_id
            )
            # self.get_logger().info("读取离散输入 (FC=02, addr=0) 完成.")

            if result.isError() or not hasattr(result, "bits"):
                # self.get_logger().warning(f"读取离散输入失败：{result}，尝试地址1")
                # self.get_logger().info("尝试读取离散输入 (FC=02, addr=1)...")
                result = self.client.read_discrete_inputs(
                    1, count=self.input_channel_count, unit=self.slave_id
                )
                # self.get_logger().info("读取离散输入 (FC=02, addr=1) 完成.")

            if result.isError() or not hasattr(result, "bits"):
                self.get_logger().warning(f"读取离散输入失败：{result}，尝试读取输入寄存器")
                self.get_logger().info("尝试读取输入寄存器 (FC=04, addr=0)...")
                result = self.client.read_input_registers(
                    start_addr, count=self.input_channel_count, unit=self.slave_id
                )
                self.get_logger().info("读取输入寄存器 (FC=04, addr=0) 完成.")

            if result.isError():
                self.get_logger().warning(f"读取输入寄存器失败：{result}，尝试读取保持寄存器")
                self.get_logger().info("尝试读取保持寄存器 (FC=03, addr=0)...")
                result = self.client.read_holding_registers(
                    start_addr, count=self.input_channel_count, unit=self.slave_id
                )
                self.get_logger().info("读取保持寄存器 (FC=03, addr=0) 完成.")

            if result.isError():
                self.get_logger().warning(f"读取保持寄存器失败：{result}，尝试读取线圈")
                self.get_logger().info("尝试读取线圈 (FC=01, addr=0)...")
                result = self.client.read_coils(
                    start_addr, count=self.input_channel_count, unit=self.slave_id
                )
                self.get_logger().info("读取线圈 (FC=01, addr=0) 完成.")

            if result.isError():
                self.get_logger().error(f"读取输入状态失败！错误码：{result}")
                return

            input_status = []
            if hasattr(result, "bits"):
                for i in range(self.input_channel_count):
                    status = 1 if i < len(result.bits) and result.bits[i] else 0
                    input_status.append(status)
            else:
                for i in range(self.input_channel_count):
                    status = 1 if result.registers[i] == 1 else 0
                    input_status.append(status)

            status_msg = Int32MultiArray()
            status_msg.data = input_status
            self.input_pub.publish(status_msg)
            self.get_logger().debug(f"输入通道状态（1-8 路）：{input_status}（0=未触发，1=触发）")
        finally:
            self.read_lock.release()

    def destroy_node(self):
        """节点销毁时关闭 Modbus 连接"""
        if self.connection:
            self.client.close()
            self.get_logger().info("IO 模块 Modbus 连接已关闭")
        super().destroy_node()

def main(args=None):
    rclpy.init(args=args)
    io_node = IoModbusNode()
    try:
        rclpy.spin(io_node)
    except KeyboardInterrupt:
        io_node.get_logger().info("节点被手动终止")
    finally:
        try:
            io_node.destroy_node()
        except Exception:
            pass
        try:
            rclpy.shutdown()
        except Exception:
            pass

if __name__ == "__main__":
    main()
