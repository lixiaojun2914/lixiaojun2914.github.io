---
title: "机器学习算法（二）：神经网络与激活函数"
slug: ml-neural-networks
date: "2026-12-04"
lastmod: "2026-12-04"
draft: false
description: "从仿射变换和 XOR 出发，用 NumPy 实现五分类网络与 SGD，再介绍激活函数、残差连接与归一化。"
categories:
    - 机器学习与深度学习
tags:
    - 机器学习
    - 神经网络
    - NumPy
---

全连接层反复使用同一个式子 \(z=Wx+b\)。如果只将这样的层叠起来，整个模型仍可写成一次仿射变换。本文用 XOR 分类说明这个限制，再加入激活函数，用 NumPy 写出前向传播、反向传播和 SGD，并在五分类数据上检验模型。最后介绍残差连接，以及 BatchNorm 与 LayerNorm 怎样处理一批数据。

## 一、从仿射变换到全连接层

标量方程 \(y=wx+b\) 将一个输入变成一个输出。输入为 \(d\) 维列向量时，一个输出就是各输入的加权和加偏置。若需要 \(m\) 个输出，就把 \(m\) 组权重按行排成矩阵。

\[
z=Wx+b.
\]

\(W\) 有 \(m\) 行、\(d\) 列。每一行用于计算对应的一个输出，每个输出都可以使用全部输入特征，这就是「全连接」的含义。\(Wx+b\) 是仿射变换，若 \(b=0\)，才是线性变换。

NumPy 实现把一批样本按行存入 \(X\)，因此批量写法为 \(Z=XW^\mathsf T+b\)。若 \(X\) 的形状是 \((N,d)\)，则 \(W^\mathsf T\) 的形状为 \((d,m)\)，输出 \(Z\) 的形状为 \((N,m)\)。偏置 \(b\) 在加法时广播到每一行。

## 二、偏置的增广表示

给输入末尾追加一个恒为 \(1\) 的分量，把偏置拼成权重矩阵的最后一列，原式便可写成一次矩阵乘法。

\[
\widetilde x=\begin{bmatrix}x\\1\end{bmatrix},\qquad
\widetilde W=\begin{bmatrix}W&b\end{bmatrix},\qquad
\widetilde W\widetilde x=Wx+b.
\]

例如，取 \(x=(1,2)^\mathsf T\)，两行权重分别为 \((2,-1)\) 和 \((1,3)\)，偏置为 \((4,-2)^\mathsf T\)。两种写法都得到 \((4,5)^\mathsf T\)。

~~~python
import numpy as np

X = np.array([[1, 2]])
W = np.array([[2, -1], [1, 3]])
b = np.array([4, -2])
X_aug = np.column_stack((X, np.ones(len(X))))
W_aug = np.column_stack((W, b))
np.testing.assert_array_equal(X @ W.T + b, X_aug @ W_aug.T)
~~~

下面的训练代码分别保存 \(W\) 和 \(b\)，方便辨认各参数的形状及梯度。

## 三、线性不可分与特征映射

如果两层之间没有激活函数，把第一层代入第二层便有

\[
W_2(W_1x+b_1)+b_2=(W_2W_1)x+W_2b_1+b_2.
\]

因此，继续增加仿射层，模型仍只有一次仿射变换的表达能力。二分类时，若两个类别的得分都是输入的仿射函数，比较两个得分等价于判断其差的符号，二维决策边界至多是一条直线。

XOR 的输入是 \((0,0),(0,1),(1,0),(1,1)\)。两个坐标相同时类别为 \(0\)，不同时为 \(1\)。两类各自连接起来的线段在正方形中心相交，因而找不到一条直线将两类完全分开。

![左图是二维 XOR 数据，右图将样本映射到三维后用一个平面分开两类](xor-feature-map.svg)

构造特征映射 \(u=(x_1,x_2,x_1x_2)\)。映射后的四点代入 \(s=u_1+u_2-2u_3\)，输入的两个坐标相等时得分为 \(0\)，不等时得分为 \(1\)，所以平面 \(s=0.5\) 可以分开两个类别。左图说明原坐标中的限制，右图展示变换后的分隔方式。新增的乘积项改变了样本的表示，单纯增加维数并不能保证线性可分。

神经网络可以用可学习的权重和非线性激活构造特征。本文选用 ReLU，即 \(\phi(z)=\max(0,z)\)。把它插在两个仿射层之间，整个模型就具有非线性的表达能力。

用两个 ReLU 单元就能手算一个 XOR 分类器。先令 \(s=x_1+x_2\)，再计算两个隐藏特征和正、负类的得分差。

\[
h_1=\operatorname{ReLU}(s),\qquad
h_2=\operatorname{ReLU}(s-1),\qquad
r=h_1-2h_2-\tfrac12.
\]

| 输入 \((x_1,x_2)\) | 两个隐藏特征 \((h_1,h_2)\) | 得分差 \(r\) | 预测类别 |
| --- | --- | ---: | ---: |
| \((0,0)\) | \((0,0)\) | \(-0.5\) | 0 |
| \((0,1)\) | \((1,0)\) | \(0.5\) | 1 |
| \((1,0)\) | \((1,0)\) | \(0.5\) | 1 |
| \((1,1)\) | \((2,1)\) | \(-0.5\) | 0 |

令负类得分为 \(0\)、正类得分为 \(r\)，选择得分较高的类别即可分对四个点。第二个隐藏单元只有在 \(s\) 大于 \(1\) 时才产生正输出，因此最后一层可以把 \((1,1)\) 的得分拉回阈值以下。这个例子中的权重由我们指定。接下来的实验改用五分类数据，由 SGD 从随机初值学习分类边界。

## 四、用 NumPy 实现四层网络

### 4.1 前向传播与损失

按输入层、两个隐藏层和输出层计，实验网络的宽度为 \(2\to24\to16\to5\)。两个隐藏层均使用 ReLU，输出层为五个互斥类别分别产生一个 logit。

\[
Z_1=XW_1^\mathsf T+b_1,\qquad H_1=\operatorname{ReLU}(Z_1)
\]

\[
Z_2=H_1W_2^\mathsf T+b_2,\qquad H_2=\operatorname{ReLU}(Z_2)
\]

\[
Z_3=H_2W_3^\mathsf T+b_3
\]

批次中的每一行对应一个样本。对 \(N\) 个样本，\(X\)、\(H_1\)、\(H_2\) 和 \(Z_3\) 的形状分别为 \((N,2)\)、\((N,24)\)、\((N,16)\) 和 \((N,5)\)。

Softmax 沿类别轴计算概率。设单个样本的 logits 为 \(\boldsymbol z\)，类别数为 \(C\)，则类别 \(k\) 的概率为

\[
p_k=\frac{\exp(z_k)}{\sum_{j=0}^{C-1}\exp(z_j)}
\]

记 \(\boldsymbol y\) 为单个样本的真实标签分布，\(y_k\) 和 \(p_k\) 分别是标签分布与预测分布赋给类别 \(k\) 的概率。交叉熵用预测分布衡量各类别的自信息量，再按真实标签分布取期望。令 \(K\) 表示服从真实标签分布的类别，则

\[
\ell(\boldsymbol y,\boldsymbol p)
=\mathbb E_{K\sim\boldsymbol y}\bigl[-\log p_K\bigr]
=-\sum_{k=0}^{C-1}y_k\log p_k
\]

本实验用 one-hot 编码表示真实标签。比如五分类中的类别 \(2\) 写作 \((0,0,1,0,0)\)。标签中唯一的 \(1\) 位于真实类别 \(c\)。先从预测概率向量中取出该位置的分量 \(p_c\)，再对 \(p_c\) 取负对数，得到单样本损失。将各样本的损失收集为向量 \(\boldsymbol\ell\)，再对批次取平均。

\[
\ell=-\log p_c,\qquad L=\operatorname{mean}(\boldsymbol\ell)
\]

批次标签矩阵 \(Y\) 与预测概率矩阵 \(P\) 同形状，每行对应一个样本。预测类别时，选择 logit 最大的类别即可，因为 softmax 保持同一样本内的得分顺序。

### 4.2 梯度记号与链式法则

对列向量到列向量的映射 \(y=f(x)\)，本文采用分母布局，记 \(D_x y=\partial y/\partial x\)。矩阵的行对应输入，列对应输出，因此 \(dy=(D_x y)^\mathsf T dx\)。若 \(L\) 为标量损失，链式法则为

\[
\nabla_x L=(D_x y)\nabla_y L
\]

对批量矩阵 \(A\)，用 \(dL=\langle\nabla_A L,dA\rangle_F\) 读出与 \(A\) 同形状的梯度。这里的 Frobenius 内积将两个矩阵逐元素相乘再求和。

### 4.3 Softmax 与交叉熵的实现

#### 4.3.1 对 logits 求梯度

对本实验的 one-hot 标签，将 softmax 代入化简后的单样本损失 \(-\log p_c\)，展开对数得到

\[
\ell=\log\Bigl(\sum_{j=0}^{C-1}\exp(z_j)\Bigr)-z_c
\]

第一项对 \(z_k\) 的导数是 \(p_k\)，所以对整个 logits 向量的梯度为 \(\boldsymbol p\)。第二项的梯度为 \(-\boldsymbol y\)，其中 \(\boldsymbol y\) 是类别 \(c\) 的独热标签。将各样本的梯度按行排列并计入批次平均，得到传回输出层的梯度。

\[
\nabla_{Z_3}L=\frac{P-Y}{N}
\]

#### 4.3.2 NumPy 实现中的数值稳定性

`softmax` 计算类别概率，`cross_entropy_error` 计算交叉熵，`SoftmaxWithLoss` 组织这两项计算并缓存反向传播需要的概率和标签。类与函数的组织方式沿用 [bp.py](https://github.com/lixiaojun2914/code/blob/master/machine_learning/bp.py)。

对于 `float64`，`np.exp` 的输入超过约 \(709.78\) 时会向上溢出为 `inf`，归一化时的 `inf / inf` 会得到 `nan`。Softmax 的分子和分母同乘 \(\exp(-m)\)，概率保持相同。

\[
\frac{\exp(z_k)}{\sum_j\exp(z_j)}
=\frac{\exp(z_k-m)}{\sum_j\exp(z_j-m)}
\]

代码沿类别轴逐样本取 \(m=\max_j z_j\)。对有限 logits，平移后的指数参数至多为零，因此指数运算不会上溢。若改用整个批次的最大值，一行约为 \(-800\) 的 logits 减去全局最大值 \(5\) 后会变成约 \(-805\)，这一行的指数项会全部下溢为零，归一化就会遇到 `0 / 0`。逐样本减最大值保证每行至少有一项是 \(\exp(0)=1\)，所以即使个别项下溢为零，分母也至少为 \(1\)。

交叉熵也使用逐样本平移后的得分。代码用 `np.logaddexp.reduce` 计算指数和的对数，再减去真实类的平移后得分。真实类别的概率即使在浮点计算中下溢为零，损失仍可直接从 logits 得到。例如 logits 为 \((1000,0,0,0,-1000)\)、真实类别为 \(4\) 时，损失约为 \(2000\)。

~~~python
def softmax(x):
    shifted = x - np.max(x, axis=-1, keepdims=True)
    exp_x = np.exp(shifted)
    return exp_x / np.sum(exp_x, axis=-1, keepdims=True)


def cross_entropy_error(x, y):
    shifted = x - np.max(x, axis=1, keepdims=True)
    true_class = np.argmax(y, axis=1)
    true_score = shifted[np.arange(y.shape[0]), true_class]
    return (np.logaddexp.reduce(shifted, axis=1) - true_score).mean()


def one_hot(y, class_num):
    return np.eye(class_num)[y]


class SoftmaxWithLoss:
    def __init__(self):
        self.loss = None
        self.p = None
        self.y = None

    def forward(self, x, y):
        self.y = y
        self.p = softmax(x)
        self.loss = cross_entropy_error(x, y)
        return self.loss

    def backward(self, dout=1):
        batch_size = self.y.shape[0]
        return dout * (self.p - self.y) / batch_size
~~~

### 4.4 仿射变换的反向计算

三层仿射变换各自持有一个 `Affine` 实例，分别保存参数和前向输入。以 \(A\) 表示这一层的输入，输出为 \(Z=AW^\mathsf T+\mathbf 1_N b^\mathsf T\)。其中 \(\mathbf 1_N\) 是长度为 \(N\) 的全一列向量，使同一个偏置加到每个样本上。对前向式求微分，得到

\[
dZ=dA\,W^\mathsf T+A\,dW^\mathsf T+\mathbf 1_N\,db^\mathsf T
\]

设传入的梯度为 \(G=\nabla_Z L\)，则 \(dL=\langle G,dZ\rangle_F\)。要从这个式子读出梯度，可以先把 Frobenius 内积写成迹。对同形状的实矩阵 \(U,V\)，矩阵 \(U^\mathsf T V\) 的第 \(j\) 个对角元素是第 \(j\) 列的内积，把对角元素相加便得到

\[
\langle U,V\rangle_F
=\operatorname{tr}(U^\mathsf T V)
=\sum_{i,j} U_{ij}V_{ij}
\]

迹具有循环性。只要两个乘积都有定义且为方阵，就有 \(\operatorname{tr}(M_1M_2)=\operatorname{tr}(M_2M_1)\)，因为两边相加的是同一组乘积。把连续的因子视为一组，就可以在迹内把末尾的因子移到开头，例如 \(\operatorname{tr}(M_1M_2M_3)=\operatorname{tr}(M_3M_1M_2)\)。

先看 \(dZ\) 中含 \(dW\) 的一项。写成迹后，将末尾的 \(dW^\mathsf T\) 移到开头。

\[
\begin{aligned}
\langle G,A\,dW^\mathsf T\rangle_F
&=\operatorname{tr}(G^\mathsf T A\,dW^\mathsf T)\\
&=\operatorname{tr}(dW^\mathsf T G^\mathsf T A)\\
&=\langle dW,G^\mathsf T A\rangle_F
\end{aligned}
\]

内积对称，所以与 \(dW\) 配对的 \(G^\mathsf T A\) 就是权重梯度。整理输入项时，用同样的方法把 \(\operatorname{tr}(G^\mathsf T dA\,W^\mathsf T)\) 写成 \(\operatorname{tr}((GW)^\mathsf T dA)\)，就能读出输入梯度。偏置项中，每个样本的同一输出分量都加上同一个 \(db\)，因此沿样本轴累加上游梯度。

\[
\nabla_A L=GW,\qquad
\nabla_W L=G^\mathsf T A,\qquad
\nabla_b L=G^\mathsf T\mathbf 1_N
\]

`backward` 把参数梯度保存到 `dw` 和 `db`，并返回输入梯度。

~~~python
class Affine:
    def __init__(self, w, b):
        self.w = w
        self.b = b
        self.x = None
        self.dw = None
        self.db = None

    def forward(self, x):
        self.x = x
        return x @ self.w.T + self.b

    def backward(self, dout):
        self.dw = dout.T @ self.x
        self.db = dout.sum(axis=0)
        return dout @ self.w
~~~

### 4.5 ReLU 的反向计算

令 \(R\) 为 ReLU 的逐元素导数。正输入处取 \(1\)，负输入处取 \(0\)，实现中在不可导的零点也取 \(0\)。设该层的输入为 \(Z\)、输出为 \(H\)。由局部微分 \(dH=R\odot dZ\) 可知，将收到的梯度与 \(R\) 逐元素相乘，就得到激活前的梯度。

\[
\nabla_Z L=\nabla_H L\odot R
\]

`ReLU.forward` 保存正输入的位置。`backward` 用这个布尔掩码生成新的梯度数组。

~~~python
class ReLU:
    def __init__(self):
        self.mask = None

    def forward(self, x):
        self.mask = x > 0
        return np.maximum(0, x)

    def backward(self, dout):
        return dout * self.mask
~~~

### 4.6 组装网络

网络依次调用各层的 `forward` 得到 logits。预测概率时调用 `softmax`。训练时，`SoftmaxWithLoss` 计算损失并给出 logits 的梯度，再由各层按相反顺序调用 `backward`。

~~~python
class Network:
    def __init__(self, params, nonlinear=True):
        self.affine_layers = [Affine(w, b) for w, b in zip(params[::2], params[1::2])]
        self.layers = []
        for layer in self.affine_layers[:-1]:
            self.layers.append(layer)
            if nonlinear:
                self.layers.append(ReLU())
        self.layers.append(self.affine_layers[-1])
        self.last_layer = SoftmaxWithLoss()

    def forward(self, x):
        for layer in self.layers:
            x = layer.forward(x)
        return x

    def predict_proba(self, x):
        return softmax(self.forward(x))

    def loss(self, x, y):
        return self.last_layer.forward(self.forward(x), y)

    def gradients(self, x, y):
        self.loss(x, y)
        dout = self.last_layer.backward()
        for layer in reversed(self.layers):
            dout = layer.backward(dout)
        grads = []
        for layer in self.affine_layers:
            grads.extend((layer.dw, layer.db))
        return grads
~~~

每个层实例的缓存对应最近一次前向传播，因此每批数据先做前向计算，再使用这批数据的缓存反向传播。完整脚本在避开 ReLU 折点的初始化处，用中心有限差分核对各参数的梯度。

## 五、用小批量 SGD 训练五分类模型

### 5.1 数据与训练

构造五个同心圆，半径依次为 \(0.25\)、\(0.65\)、\(1.05\)、\(1.45\) 和 \(1.85\)，每个圆对应一个类别。模型的输入只有二维坐标 \((x_1,x_2)\)。每个圆等角度取 \(24\) 个训练点，再将取样角度整体移过半个步长得到 \(24\) 个测试点。训练集和测试集各有 \(120\) 个样本，测试点与训练点交错分布在相同圆周上。

~~~python
def ring_data(offset):
    radii = np.array([0.25, 0.65, 1.05, 1.45, 1.85])
    angles = 2 * np.pi * (np.arange(24) + offset) / 24
    directions = np.column_stack((np.cos(angles), np.sin(angles)))
    x = (radii[:, None, None] * directions).reshape(-1, 2)
    labels = np.repeat(np.arange(len(radii)), len(angles))
    return x, labels
~~~

每轮打乱训练集，按每批 16 个样本更新参数，最后一批为 8 个样本。学习率为 0.05，共训练 800 轮。两个模型使用相同的初始权重和样本顺序。权重用随机种子 42 初始化，各层的标准差为 \(\sqrt{2/d}\)，其中 \(d\) 是该层的输入宽度，偏置初始化为零。打乱样本使用随机种子 7。对照模型移除两个 ReLU，三层仿射变换合成后仍是一次仿射变换。

~~~python
WIDTHS = (2, 24, 16, 5)


def init():
    rng = np.random.default_rng(42)
    params = []
    for fan_in, fan_out in zip(WIDTHS, WIDTHS[1:]):
        w = rng.normal(0, np.sqrt(2 / fan_in), (fan_out, fan_in))
        params.extend((w, np.zeros(fan_out)))
    return params


def train(x, y, nonlinear):
    params = init()
    rng = np.random.default_rng(7)
    network = Network(params, nonlinear)
    history = [network.loss(x, y)]
    for _ in range(800):
        order = rng.permutation(len(x))
        for start in range(0, len(x), 16):
            batch = order[start:start + 16]
            grads = network.gradients(x[batch], y[batch])
            for param, grad in zip(params, grads):
                param -= 0.05 * grad
        history.append(network.loss(x, y))
    return params, np.array(history)
~~~

训练时调用 `x_train, labels = ring_data(0)`，用 `one_hot(labels, 5)` 得到标签矩阵。测试时取 `ring_data(0.5)`，将预测类别与整数标签比较。

### 5.2 分类结果

| 隐藏层 | 训练集平均交叉熵 | 训练集正确数 | 测试集平均交叉熵 | 测试集正确数 |
| --- | ---: | ---: | ---: | ---: |
| 仅仿射变换 | 1.609600 | 23/120 | 1.609600 | 22/120 |
| 两层 ReLU | 0.002402 | 120/120 | 0.002587 | 120/120 |

![五分类模型的预测区域与训练损失。含 ReLU 的模型形成了与同心圆相对应的分区](five-class-training.svg)

左、中两图的背景表示预测类别，圆点的颜色表示测试样本的真实类别。仅仿射模型的每个类别判别区域由多个半平面相交而成，是凸的。若整个外圈都判为同一类，其凸包内的样本也会落入该类。带 ReLU 的模型形成了近似环形的分类区域，五个圆上的测试点均落在对应区域内。右图展示训练集平均交叉熵随轮数的变化。

## 六、常用激活函数、门控与输出变换

### 6.1 逐元素激活

选择隐藏层激活时，可以比较输出范围、负输入怎样处理，以及导数在各个输入区间有多大。图中蓝实线为函数，绿虚线为导数，各面板的纵轴尺度单独设置。

![Sigmoid、tanh、ReLU、Leaky ReLU、GELU 和 SiLU 的函数及导数](activation-curves.svg)

| 函数 | 数学形式 | 性质与用途 |
| --- | --- | --- |
| Sigmoid | \(\sigma(z)=(1+e^{-z})^{-1}\) | 输出在 \((0,1)\)，可把单个 logit 转为正类概率。导数为 \(\sigma(z)(1-\sigma(z))\)，在两端趋于零。 |
| Tanh | \(\tanh z\) | 输出在 \((-1,1)\)，关于原点对称。导数为 \(1-\tanh^2 z\)，绝对输入较大时趋于零。 |
| ReLU | \(\max(0,z)\) | 正半轴斜率为 \(1\)，负半轴斜率为 \(0\)。某个单元若对所有训练输入一直处于负半轴，这条支路便不会传回梯度。 |
| Leaky ReLU | \(\max(\alpha z,z)\)，其中 \(\alpha\in(0,1)\) | 负半轴保留斜率 \(\alpha\)，图中取 \(0.1\)。 |
| GELU | \(z\Phi(z)\)，\(\Phi\) 是标准正态分布的 CDF | 平滑地调节输入的保留程度。导数为 \(\Phi(z)+z\varphi(z)\)，其中 \(\varphi\) 为标准正态密度。见 [GELU 原论文](https://arxiv.org/abs/1606.08415)。 |
| SiLU | \(z\sigma(z)\) | 用 sigmoid 对输入进行平滑缩放。导数为 \(\sigma(z)+z\sigma(z)(1-\sigma(z))\)。 |

### 6.2 门控单元：GLU、ReGLU、GEGLU 与 SwiGLU

对同一个输入 \(x\) 做两次仿射变换。内容支路得到 \(u=W_u x+b_u\)，门控支路得到 \(v=W_v x+b_v\)。两条支路的输出维数相同。对 \(v\) 做逐元素激活，再与 \(u\) 逐元素相乘，得到门控输出

\[
h=u\odot\phi(v).
\]

四种写法共用这两条支路，只更换门控支路的激活函数。门控结构也可以用于 Transformer 的前馈层，后面再讨论完整的前馈层。见 [GLU 原论文](https://arxiv.org/abs/1612.08083)与 [GLU Variants Improve Transformer](https://arxiv.org/abs/2002.05202)。

| 单元 | 门控函数 \(\phi\) | 门控值的特点 |
| --- | --- | --- |
| GLU | Sigmoid | 在 \(0\) 和 \(1\) 之间，按比例衰减内容支路。 |
| ReGLU | ReLU | 门控输入为负时将对应通道置零，门控输入大于 \(1\) 时可以放大。 |
| GEGLU | GELU | 平滑变化，门控输入为负时仍可能得到小的负值。 |
| SwiGLU | SiLU，即 \(v\sigma(v)\) | 同样平滑，允许负门控值，也能在正半轴放大内容。 |

例如，内容支路输出 \(u=(2,3)\)，门控支路输出 \(v=(-1,2)\)。ReGLU 的门控值为 \((0,2)\)，所以结果是 \((0,6)\)。这一组输入同时展示了关闭和放大两个通道。GLU 的门控值约为 \((0.269,0.881)\)，两个通道则都被衰减。

~~~python
from math import erf
import numpy as np

u = np.array([2., 3.])
v = np.array([-1., 2.])
sigmoid_v = 1 / (1 + np.exp(-v))
gelu_v = 0.5 * v * (1 + np.array([erf(t / np.sqrt(2)) for t in v]))

print(u * sigmoid_v)           # GLU
print(u * np.maximum(v, 0))    # ReGLU
print(u * gelu_v)              # GEGLU
print(u * v * sigmoid_v)       # SwiGLU
~~~

### 6.3 Softmax 与类别概率

对一个三分类样本，若 logits 为 \((\ln 2,\ln 3,\ln 5)\)，取指数得到 \((2,3,5)\)。每一项除以三项之和 \(10\)，得到概率 \((0.2,0.3,0.5)\)。预测结果是第三类。若真实类别为第二类，交叉熵就是 \(-\ln 0.3\)。

## 七、残差连接

残差块将输出写为 \(y=x+F(x)\)。输入 \(x\) 经恒等支路传到加法节点，\(F(x)\) 经变换支路传到同一节点。如果形状不同，可以用投影 \(P(x)\) 对齐，得到 \(y=P(x)+F(x)\)。

![输入分成恒等支路和变换支路，两条支路在加法节点合并](residual-block.svg)

上支路直接传递输入，下支路学习改变量。若 \(F(x)=0\)，块就实现恒等映射。在恒等支路的情形，设 \(g=\nabla_y L\)，\(D_x F\) 是 \(F\) 对输入的分母布局雅可比矩阵，则

\[
\nabla_x L=(I+D_x F)g=g+(D_x F)g.
\]

第一项来自恒等支路，梯度可以直接传回。第二项来自变换支路。两项仍可能相互抵消，实际梯度大小取决于 \(F\) 和上游梯度。见 [ResNet 原论文](https://arxiv.org/abs/1512.03385)。

## 八、BatchNorm 与 LayerNorm

前一层的输出会成为后一层的输入。若这些数值的中心或尺度随训练变化，后一层接收到的输入也会变化。归一化先按选定范围重新中心化、调整尺度，再由可学习的参数决定传给下一层的数值范围。

两种归一化都先减去均值，除以带有稳定常数 \(\varepsilon\) 的标准差，再用可学习的 \(\gamma,\beta\) 缩放和移动结果。

\[
\widehat x=\frac{x-\mu}{\sqrt{v+\varepsilon}},\qquad y=\gamma\widehat x+\beta.
\]

区别在于均值 \(\mu\) 和方差 \(v\) 的统计范围。设全连接层输入 \(X\) 有 \(N\) 行样本、\(D\) 列特征。

| 方法 | 训练时 | 推理时 |
| --- | --- | --- |
| BatchNorm | 每列特征跨批次样本统计，沿轴 \(0\) 计算。 | 通常使用训练中累计的运行均值和方差。见 [BatchNorm 原论文](https://proceedings.mlr.press/v37/ioffe15.html)。 |
| LayerNorm | 对每行样本的特征统计，在此例中沿轴 \(1\) 计算。 | 对当前样本的同一组特征重新统计。见 [LayerNorm 原论文](https://arxiv.org/abs/1607.06450)。 |

取 \(\gamma=1,\beta=0\)。第二幅图中每列各用一组统计量，第三幅图中每行各用一组统计量。

![同一三行两列矩阵分别按列和按行归一化的结果](normalization-axes.svg)

~~~python
def normalize(x, axis, gamma=1., beta=0., eps=1e-5):
    mean = x.mean(axis=axis, keepdims=True)
    var = x.var(axis=axis, keepdims=True)
    return gamma * (x - mean) / np.sqrt(var + eps) + beta

x = np.array([[1., 3.], [2., 5.], [3., 7.]])
other = np.array([[1., 3.], [10., 10.], [11., 11.]])
print(normalize(x, axis=0)[0], normalize(other, axis=0)[0])
print(normalize(x, axis=1)[0], normalize(other, axis=1)[0])
~~~

第一行的输入始终是 \((1,3)\)。只换同批其余样本，使用当前批次统计量的 BatchNorm 会把第一行的输出从约 \((-1.225,-1.225)\) 改为 \((-1.408,-1.405)\)，LayerNorm 的结果仍约为 \((-1,1)\)。此代码演示统计轴，BatchNorm 的运行统计量需在训练时另外维护。前面的五分类实验使用小批量 SGD，网络里未加入归一化层。

## 九、实验复现

运行环境为 Apple Silicon Mac 的 CPU，Python 3.12.16、NumPy 2.5.5 和 Matplotlib 3.11.2。下载 [neural_network.py](neural_network.py) 与 [绘图样式](blog-figures.mplstyle) 到同一目录，执行：

~~~bash
python neural_network.py
~~~

脚本用固定随机种子初始化权重和打乱样本，核对增广矩阵、XOR 分隔平面与反向传播的梯度，并输出训练和归一化结果。四张数值实验图写入脚本所在目录。
