README.md

这是一个用于通过Modbus RTU协议与RS485/RS232数字量IO模块进行通信的ROS2节点。它能够读取数字输入（DI）的状态，并控制数字输出（DO，如继电器或晶体管）。

## 主要功能

- **读取输入状态**: 周期性地读取IO模块的数字输入通道，并将状态发布到ROS2话题。
- **控制输出状态**: 订阅一个ROS2话题，接收指令以控制IO模块的数字输出通道。
- **高度可配置**: 支持通过ROS2参数在启动时配置串口、波特率、校验位、从站ID等所有关键通信参数。

## 依赖

- `rclpy`
- `std_msgs`
- `pymodbus`

在运行此节点前，请确保已安装`pymodbus`库：
```bash
pip install pymodbus
```

## 如何运行节点

使用`ros2 run`命令启动节点，并通过`--ros-args -p`来传递所有必要的通信参数。

**启动命令示例:**

```bash
ros2 run io_module io_modbus_node --ros-args \
-p port:="/dev/ttyS4" \
-p baudrate:=38400 \
-p parity:=NONE \
-p stopbits:=1 \
-p bytesize:=8 \
-p timeout:=1.5 \
-p slave_id:=1 \
-p input_channel_count:=8 \
-p method:=rtu
```

### 关键参数说明

- `port`: IO模块连接的串口设备文件路径 (例如 `"/dev/ttyS4"` 或 `"/dev/ttyUSB0"`)。
- `baudrate`: 通信波特率 (例如 `9600`, `19200`, `38400`)。
- `parity`: 校验位。可选项为 `NONE`, `EVEN`, `ODD`。
- `slave_id`: IO模块的Modbus从站地址 (一个整数，通常是 `1`)。
- `input_channel_count`: 要读取的数字输入通道的数量。

---

## ROS2 API (话题)

### 1. 读取输入开关量 (DI)

节点将输入通道的状态发布到此话题。

- **话题名称**: `/io_module/input_status`
- **消息类型**: `std_msgs/msg/Int32MultiArray`
- **数据格式**: 消息中的`data`字段是一个整数数组，按顺序代表从通道1开始的各个输入通道的状态。
  - `1`: 代表输入触发 (例如，传感器检测到物体，开关闭合)。
  - `0`: 代表输入未触发。
- **示例**: 如果`input_channel_count`为8，一个可能的消息内容是`data: [0, 1, 0, 0, 1, 0, 0, 0]`，表示第2和第5个输入通道被触发。

#### Python订阅示例

下面是一个如何在您自己的ROS2节点中订阅并处理输入状态的示例：

```python
import rclpy
from rclpy.node import Node
from std_msgs.msg import Int32MultiArray

class MyInputSubscriber(Node):
    def __init__(self):
        super().__init__('my_input_subscriber')
        self.subscription = self.create_subscription(
            Int32MultiArray,
            '/io_module/input_status',
            self.status_callback,
            10)
        self.get_logger().info("订阅器已启动，等待IO模块状态...")

    def status_callback(self, msg):
        # msg.data 是一个包含所有输入通道状态的列表
        self.get_logger().info(f"接收到IO状态: {msg.data}")
        
        # 示例：检查第2个输入通道是否触发
        if len(msg.data) >= 2 and msg.data[1] == 1:
            self.get_logger().info("检测到通道2已触发！执行相应操作...")

def main(args=None):
    rclpy.init(args=args)
    subscriber = MyInputSubscriber()
    rclpy.spin(subscriber)
    subscriber.destroy_node()
    rclpy.shutdown()

if __name__ == '__main__':
    main()
```

### 2. 控制输出开关量 (DO)

通过向此话题发布消息来控制一个输出通道（例如，闭合或断开一个继电器）。

- **话题名称**: `/io_module/output_control`
- **消息类型**: `std_msgs/msg/Int32MultiArray`
- **数据格式**: 消息中的`data`字段必须是一个包含**两个整数**的数组 `[channel, status]`。
  - `channel`: 您想要控制的输出通道号 (从1开始)。
  - `status`:
    - `1`: 打开/闭合输出 (例如，闭合继电器)。
    - `0`: 关闭/断开输出 (例如，断开继电器)。

#### Python发布示例

下面是如何在您自己的ROS2节点中发布指令来控制输出通道的示例。

**方法一：使用命令行**

您可以快速地通过命令行来测试输出控制。

```bash
# 控制通道3闭合 (ON)
ros2 topic pub /io_module/output_control std_msgs/msg/Int32MultiArray "data: [3, 1]"

# 控制通道3断开 (OFF)
ros2 topic pub /io_module/output_control std_msgs/msg/Int32MultiArray "data: [3, 0]"
```

**方法二：在Python节点中发布**

```python
import rclpy
from rclpy.node import Node
from std_msgs.msg import Int32MultiArray
import time

class MyOutputController(Node):
    def __init__(self):
        super().__init__('my_output_controller')
        self.publisher_ = self.create_publisher(Int32MultiArray, '/io_module/output_control', 10)
        self.get_logger().info("输出控制器已准备就绪。")

    def control_output(self, channel, status):
        msg = Int32MultiArray()
        msg.data = [channel, status]
        self.publisher_.publish(msg)
        self.get_logger().info(f"发送指令: 控制通道 {channel} 状态为 {'ON' if status == 1 else 'OFF'}")

def main(args=None):
    rclpy.init(args=args)
    controller = MyOutputController()

    # --- 示例操作 ---
    # 等待节点完全启动
    time.sleep(2)

    # 1. 打开第5通道
    controller.control_output(channel=5, status=1)
    time.sleep(3) # 等待3秒

    # 2. 关闭第5通道
    controller.control_output(channel=5, status=0)
    
    # 保持节点运行一段时间以确保消息发送
    time.sleep(1)

    controller.destroy_node()
    rclpy.shutdown()

if __name__ == '__main__':
    main()
```