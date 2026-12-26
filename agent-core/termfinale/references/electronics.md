# 模电与数电讲义

这些是讲义正文 blocks 的示例。先找原图，按实际条件选图，别让学生提供代码。读图题、复杂电路或器件型号与接线不确定时，按 deliver.md 用已核对的原图。为原题重画时逐一核对节点、极性、引脚和单位。下列结果图会给出答案，禁止当作考试题面。

## 模电

`{"kind":"analog","preset":"inverting","ohms":{"Rin":10000,"Rf":40000}}`

- NPN 分压偏置共射 common_emitter、共基 common_base、射极跟随 emitter_follower，NMOS 共源 common_source。
- 理想运放省略电源脚。反相 inverting、同相 noninverting、双输入反相加法 summing 可选填整套 ohms（Ω），分别为 Rin/Rf、Rg/Rf、R1/R2/Rf。核对报告 ideal_gain，只有线性负反馈、输出未饱和时才适用。未给参数省略 ohms，不能照搬示例数值。
- 跟随 follower、反相积分 integrator、反相微分 differentiator、半波整流 halfwave、桥式整流 bridge、并联稳压 zener 均为符号示意。用 note 补充读图要点。不存在工作点或暂态仿真。

### 自定义接线

`{"kind":"analog","preset":"custom","parts":["NPN Q1 C B E","R RC VCC C","R RE E GND","R R1 VCC B","R R2 B GND","C Cin IN B","C Cout C OUT","C CE E GND"]}`

每行依次为类型、编号、节点。最多 12 件。编号、节点均用字母开头的 1–7 位英文字母或数字，区分大小写。端口可用 IN、IN1、IN2、OUT、VCC、VDD、VEE、VSS、GND，其余节点必须至少出现两次。

- R、C、L 两端。D、ZD、LED 按阳极、阴极。V 按正、负。I 从第一个节点流向第二个。
- NPN、PNP 按集、基、射。NMOS、PMOS 按漏、栅、源。OP 按同相、反相、输出。
- 单管且各支路可明确排布时自动连线，其余分支用同名网络标号连接。标号一致即同一节点。程序检查部分接线错误，不判定电路能否实际工作。自定义图只标器件编号，参数在正文或表格写明。

## 数电

`{"kind":"diagram","spec":{"kind":"logic","expr":"(A & B) | (~A & C)"}}`

变量用 A 至 H 中的 1–4 个单字母，运算符为 ~ 非、& 与、^ 异或、| 或，混合运算加括号。最多 8 个输入端、5 层门。真值表按变量名排序，2–4 变量另画格雷码卡诺图。程序逐行复核与或式，非唯一解，不自动圈组。同名输入表示同一信号。

`{"kind":"diagram","spec":{"kind":"flipflop","device":"JK","edge":"falling","initial":0,"j":"011011","k":"001111"}}`

D 只填 d，T 只填 t，JK 同时填 j、k。输入为 2–16 个周期的等长二进制字符串，每位对应一次有效沿的采样值。initial 为初始 Q，edge 取 rising 或 falling，虚线为有效沿。输出按报告 q_after 核对。忽略延时，输入在非有效沿切换，不含异步置位或复位。题中未给初态或采样沿时先核对，不擅自取零。单个逻辑门的输入波形用 deliver.md 的 timing。
