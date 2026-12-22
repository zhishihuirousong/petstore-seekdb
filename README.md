# 智能宠物店管理系统（SeekDB）

> 数据库系统课程实验 · 题目三：基于 SeekDB 的智能宠物店管理系统
>
> 业务主体是「宠物店」这条完整链路（在售浏览 → 下单 → 支付 → 完成 / 取消，以及洗护寄养预约），
> 数据库用 SeekDB；智能功能是**以图搜宠物**：用 CLIP 把照片编码成向量，在 SeekDB 里做向量检索，
> 再把命中的宠物**回业务表**取出品种、状态、价格等结构化信息。
> 智能功能读的是本系统自己的业务数据，不是外挂一个聊天窗口。

---

## 1. 功能一览

### 1.1 面向客户的业务

| 功能 | 说明 |
| --- | --- |
| 在售宠物浏览 | 按物种 / 品种 / 价格区间 / 关键字筛选，分页展示 |
| 宠物详情 | 展示编号、品种、性别、生日、疫苗、性格描述与售价 |
| 在线下单 | 选中宠物下单，金额取库里的售价，15 分钟不支付自动视为放弃（见 §5） |
| 我的订单 | 仅能看到自己的订单 |
| 订单取消 | 待支付状态下可取消，宠物自动回到「在售」 |
| 洗护 / 寄养预约 | 选择宠物、服务项目与时段，同一只宠物同一时刻不允许重复预约 |
| 以图搜宠物 | 上传照片，按视觉相似度返回在售宠物，并展示其业务信息 |

### 1.3 宠物图片与检索数据的一致性

图片是「以图搜宠物」的唯一入口，所以它不能靠手工灌数据，页面上就能维护：

| 操作 | 入口 | 同时发生的事 |
| --- | --- | --- |
| 上传图片 | 宠物编辑页 →「图片」卡片 | 校验扩展名/大小/真实解码 → SHA-256 去重 → 写 `pet_image`（`embed_status='待编码'`）→ 生成 512 维向量写入集合 → 回写 `已编码` |
| 设为主图 | 图片卡片 →「设为主图」 | 先清该宠物旧主图，再置新主图（封面用于列表与检索结果卡片） |
| 删除图片 | 图片卡片 →「删除」 | 删表行 + 删向量 + 删磁盘文件；只要向量还在，搜出来的卡片就会指向不存在的图 |

CLIP 权重没下载 / pyseekdb 连不上时，上传仍然成功，图片标记为「向量待生成」，
业务表不受影响 —— 向量是可重建的派生数据，`python manage.py vectors` 可补齐。

### 1.2 面向店员 / 管理员

| 功能 | 店员 clerk | 管理员 admin |
| --- | :---: | :---: |
| 查看全部订单、代客确认收款 | ✅ | ✅ |
| 新增宠物（自动生成 `PET-2026-0001` 编号） | ✅ | ✅ |
| 修改宠物资料（描述、疫苗、照片） | ✅ | ✅ |
| 修改售价 | ❌ | ✅ |
| 上架 / 下架 | ❌ | ✅ |
| 经营统计（品种维度、订单汇总、消费 TOP5） | ❌ | ✅ |
| 账号角色管理（数据库中直接维护） | ❌ | ✅ |

> 权限控制在**服务端**：`app/admin.py` 整个蓝图挂 `role_required("clerk", "admin")`，
> 改价与上下架在函数内部再校验一次角色。前端隐藏按钮只是体验，不是安全边界 —— 用普通客户账号
> 直接 POST `/admin/orders/1/pay` 会被 403 拒绝。

---

## 2. 目录结构

```
SeekDB/
├── app/
│   ├── __init__.py        应用工厂、蓝图注册、错误处理
│   ├── db.py              连接管理、查询封装、事务上下文
│   ├── errors.py          BizError 与 401/403/404 异常
│   ├── security.py        口令哈希、会话加载、登录与角色装饰器
│   ├── auth.py            登录 / 注册 / 登出
│   ├── shop.py            客户侧：浏览、详情、下单、取消、预约
│   ├── admin.py           店员与管理员：宠物维护、订单处理、统计
│   ├── search.py          以图搜宠物（上传 → 编码 → 检索 → 回表）
│   ├── vector.py          CLIP 编码 + pyseekdb 集合读写
│   ├── templates/         15 个 Jinja 模板
│   └── static/            css、上传目录（seed/ 为随仓库提供的占位图）
├── sql/
│   ├── 01_schema.sql      建库建表：8 张表 + 1 个视图 + 主外键 + 索引
│   ├── 02_seed.sql        初始化数据（由 scripts/make_seed.py 生成）
│   ├── 03_queries.sql     验收用的关键查询：JOIN / 聚合 / EXPLAIN / 事务演示
│   └── 04_smoke.sql       状态字段选型验证：ENUM + 索引的缺陷复现
├── docs/                  ER 图、架构图、流程图、设计文档、测试记录、演示截图
├── scripts/make_seed.py   生成种子数据与占位图（可重复运行）
├── tests/                 接口与业务规则测试
├── manage.py              建库 / 灌数据 / 建向量索引 / 启动
└── config.py              配置（读取 .env）
```

---

## 3. 环境准备

### 3.1 数据库：SeekDB（服务器模式）

Windows / macOS 上 pyseekdb 只支持**服务器模式**连接（嵌入式模式仅 Linux 支持），
本机用 Docker 起一个单机实例即可：

```bash
# 启动（数据目录挂到宿主机，重启不丢）
docker run -d --name seekdb -p 2881:2881 \
  -v D:/seekdb-data:/var/lib/oceanbase \
  oceanbase/seekdb

# 确认起来了：root 默认空口令
mysql -h127.0.0.1 -P2881 -uroot -e "SELECT VERSION();"
```

> * 镜像来自 Docker Hub / quay.io / ghcr.io 的 `oceanbase/seekdb`，版本与连接方式以
>   [官方部署文档](https://docs.seekdb.ai/seekdb/zh-CN/deploy-by-docker) 为准。
> * 想改 root 口令：启动时加 `-e ROOT_PASSWORD=xxx`，再把口令写进 `.env` 的 `DB_PASSWORD`。
> * 顺带还会起一个 obshell 面板，愿意的话加 `-p 2886:2886`，浏览器访问 `http://127.0.0.1:2886`。

### 3.2 Python

需要 Python 3.11+（pyseekdb 的要求）。

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` 只装业务系统所需的三件套（Flask、PyMySQL、pyseekdb），**不装智能检索也能跑完整个业务流程**。
要做以图搜宠物，再装可选的编码依赖：

```bash
pip install -r requirements-vector.txt   # torch + transformers，体积较大
```

### 3.3 配置

```bash
copy .env.example .env        # macOS / Linux: cp .env.example .env
```

默认连 `127.0.0.1:2881`、用户 `root`、空口令、库名 `petstore`，与本机 Docker 实例开箱一致；
换端口或口令时只改 `.env`。

---

## 4. 启动

```bash
python manage.py initdb     # 建库 + 建表 + 索引
python manage.py seed       # 灌入测试数据（8 品种 / 16 宠物 / 6 客户 / 6 订单 / 4 预约）
python manage.py vectors    # 可选：把 16 张宠物图编码进 SeekDB 集合
python manage.py run        # http://127.0.0.1:5000
```

其它子命令：

| 命令 | 作用 |
| --- | --- |
| `python manage.py reset` | 重建库并重灌数据（演示前恢复现场） |
| `python manage.py check` | 连通性、各表行数、订单与宠物状态一致性自检 |
| `python manage.py vectors --force` | 忽略 `embed_status` 全部重算 |

### 演示账号

| 账号 | 口令 | 角色 | 能看到什么 |
| --- | --- | --- | --- |
| `admin` | `Admin@123` | 管理员 | 全部功能，含统计与改价 |
| `clerk01` | `Clerk@123` | 店员 | 宠物维护、订单处理，不能改价 |
| `cust01` ~ `cust06` | `Cust@123` | 客户 | 只能看自己的订单与预约 |

口令用 PBKDF2-HMAC-SHA256（260000 轮 + 随机盐）存储，库里存的是
`pbkdf2_sha256$260000$<salt>$<hash>`，明文不出现在数据库和日志里。

---

## 5. 业务流程与状态一致性

### 5.1 订单状态机

```
           下单(锁行)              确认收款              完成交易
  ┌──────┐ ─────────► ┌────────┐ ─────────► ┌────────┐ ─────────► ┌────────┐
  │ 在售 │            │ 待支付 │            │ 已支付 │            │ 已完成 │
  └──────┘ ◄───────── └────────┘            └────────┘            └────────┘
      ▲      取消/超时      │
      └─────────────────────┘        （宠物状态：在售 → 已预订 → 已售）
```

* 下单时 `SELECT ... FOR UPDATE` 锁住宠物行，再校验 `status = '在售'`，
  然后插订单、改宠物状态，整个过程在一个事务里；
* 同一只宠物**只允许存在一条有效订单**，由生成列 + 唯一索引兜底（见 §6.2）；
* 支付与完成都会连带更新宠物状态，两步在同一事务内提交；
* **超过 15 分钟未支付**的订单会在下次打开订单页时被自动置为「已取消」并把宠物放回在售，
  由一条 `UPDATE pet_order JOIN pet` 完成（`app/shop.py` `expire_stale_orders`），
  不需要常驻定时任务，也不会出现「订单已取消、宠物还锁着」的中间态。

### 5.2 演示「事务回滚」的最简方式

两个终端对同一只宠物下单，第二个会在 `FOR UPDATE` 处阻塞；第一个提交后，
第二个读到 `已预订` 并抛出「该宠物已被预订」。人工验证 SQL 见 `sql/03_queries.sql` 的 Q7。

### 5.3 关键校验都在服务端

| 校验 | 位置 |
| --- | --- |
| 登录态、角色 | `app/security.py` 装饰器 |
| 金额取自数据库，不信前端传值 | `app/shop.py` `order_create` |
| 库存（宠物是否在售）、重复下单 | 事务内 `FOR UPDATE` + 唯一索引 |
| 预约时段重叠 | 事务内按服务时长（`duration_min`）判断区间是否相交，而不是只比开始时间 |
| 预约时间必须是未来 | `app/shop.py` `appointment`，早于当前时间直接拒绝 |
| 生日不得晚于今天、价格为正 | `app/admin.py` `_validate` |
| 上传文件类型与大小 | 扩展名白名单 + 5 MB + 真实解码校验 |
| 改价仅管理员 | `app/admin.py` `pet_edit` |

---

## 6. 数据库设计

### 6.1 表与关系

| 表 | 作用 | 关键约束 |
| --- | --- | --- |
| `breed` | 品种字典（猫 / 狗，体型、护理难度） | 主键 `breed_id` |
| `pet` | 宠物档案（编号、售价、状态、疫苗、健康备注） | `uk_pet_no`；`ck_pet_status` CHECK；`version` 乐观锁 |
| `pet_image` | 宠物照片，一张宠物多张图 | `uk_img_hash` 用 SHA-256 去重；`embed_status` 记录向量化进度 |
| `customer` | 客户资料（手机号、会员等级） | `uk_phone` |
| `app_user` | 登录账号，与客户一对一 | `uk_username`、`uk_user_customer`；`ck_user_role` CHECK |
| `pet_order` | 订单 | `uk_order_no`；`uk_active_pet` 防重复销售 |
| `service_item` | 服务项目（洗护、寄养、体检） | 主键 `service_id` |
| `appointment` | 预约 | `idx_appt_slot`（宠物 + 时段） |

视图 `v_pet_public` 把 `pet + breed + 封面图` 拼成「客户可见的宠物」，同时**滤掉了 `health_note`**
这类内部字段，客户侧查询只走这个视图，避免在模板里到处判断该隐藏哪一列。

### 6.2 防重复销售的生成列

```sql
active_pet_id BIGINT GENERATED ALWAYS AS (
    CASE WHEN status IN ('待支付', '已支付', '已完成') THEN pet_id END
) STORED,
UNIQUE KEY uk_active_pet (active_pet_id)
```

已取消的订单该列为 `NULL`，而 MySQL 系唯一索引允许多个 `NULL`，
于是「一只宠物最多一条有效订单」由数据库自己保证 —— 应用层忘记判断也不会卖两次。

### 6.3 索引与设计理由

| 索引 | 支撑的查询 | 为什么需要 |
| --- | --- | --- |
| `pet.idx_pet_status_intake (status, intake_date)` | 首页「在售，按入店时间倒序」 | 等值 + 排序，避免全表扫 + filesort |
| `pet.idx_pet_breed_status (breed_id, status)` | 按品种筛在售 | 品种是高基数列，放最左 |
| `pet.idx_pet_status_price (status, price)` | 在售 + 价格区间 | 状态定范围后按价格裁剪 |
| `pet.uk_pet_no` | 按编号精确查找 | 唯一性 + 点查 |
| `pet_order.idx_order_customer (customer_id, created_at)` | 「我的订单」倒序 | 避免回表排序 |
| `pet_order.uk_active_pet` | 防重复销售 | 见 §6.2 |
| `pet_image.uk_img_hash` | 同一张图不重复入库 | 也顺带避免重复编码、浪费算力 |
| `appointment.idx_appt_slot (pet_id, appoint_time)` | 预约冲突检测 | 组合索引直接定位同一宠物的时段 |

`sql/03_queries.sql` 里对关键查询都附了 `EXPLAIN`，验收时能直接看到 `key` 命中哪个索引、
`rows` 扫描量有多大。

> 说明：`birth_date <= CURDATE()` 这类含非确定性函数的校验无法写成 `CHECK`（MySQL 限制），
> 因此放在服务端 `_validate()` 里做，SQL 文件中也留了注释解释这一取舍。

### 6.4 状态字段为什么不用 ENUM（实测踩坑）

初版 `pet.status`、`pet_order.status`、`app_user.role` 都写成 `ENUM`，建库灌数一切正常，
直到跑 `02_seed.sql` 里的自检查询才发现 seekdb v1.4.0 的一个缺陷：

| 写法（`s ENUM('aa','bb')`） | 结果 |
| --- | --- |
| 无索引，`s = 'aa'` / `s IN ('aa','bb')` | 正常，返回 1 / 2 行 |
| **有索引**，`s = 'aa'` / `s IN (...)` | **报错 `(1210, 'Invalid argument')`** |
| 有索引，`s <> 'aa'`、`s LIKE 'a%'`、`s >= 'aa'`、`BINARY s = 'aa'` | 正常 |
| 有索引，把索引 `DROP` 掉后再查 | 恢复正常 |

也就是说：**ENUM 列一旦建索引，等值与 `IN` 比较就不可用**。而状态列恰恰必须建索引
（首页宠物列表、订单列表都按状态过滤），两者不能兼得，因此全库状态字段统一改为
`VARCHAR + CHECK`：

```sql
status VARCHAR(8) NOT NULL DEFAULT '在售',
CONSTRAINT ck_pet_status CHECK (status IN ('在售', '已预订', '已售', '下架')),
```

语义等价、索引可用，非法值由数据库直接拒绝（`(3819, 'check constraint violated')`），
应用层 `_validate()` 再校验一次。复现脚本：`sql/04_smoke.sql`（自建自删临时表，可重复执行）。

---

## 7. 智能检索：以图搜宠物

```
上传图片 ──► 校验(格式/大小/真实解码) ──► Chinese-CLIP 编码 512 维
                                              │
                                              ▼
                                    SeekDB 集合 pet_image_vec
                                    （向量 + pet_id / breed_id / 图片路径）
                                              │  where breed_id 下推（可选）
                                              ▼
                                    Top-K 相似图片 → 聚合到 pet_id
                                              │
                                              ▼
                     回表 v_pet_public：status='在售' 且 price<=上限
                                              │
                                              ▼
                        按相似度重排 → 卡片展示 品种/状态/价格/相似度
```

**为什么向量集合里不存价格和状态？**
这两者每天都在变（下单就变），存进向量库就要维护同步，一旦漏同步就会出现
「搜到了已售的宠物」或「显示的是昨天的价格」。所以向量库只保存**不变的定位信息**
（`pet_id`、`breed_id`、图片路径），价格与状态一律回表读 —— 检索结果永远和业务表一致。
代价是候选集需要多取一些（默认 `VECTOR_TOP_K=20`），但换来的是没有一致性问题。

**降级策略**：没装 torch / SeekDB 没起来 / 集合为空时，页面给出明确提示，业务功能照常可用。
异常统一包装成 `VectorUnavailable`，不让一个可选功能拖垮整个系统。

**索引维护**：`pet_image.embed_status`（待编码 / 已编码 / 失败）记录每张图的进度，
`python manage.py vectors` 只处理未完成的，可增量执行；新增宠物照片后重跑一次即可。

---

## 8. 测试

```bash
pip install pytest
pytest -q tests
```

测试覆盖：

| 类型 | 用例 |
| --- | --- |
| 正常流程 | 登录 → 下单 → 支付 → 完成，宠物状态随之变化 |
| 非法输入 | 空图片、非图片文件、超大文件、负数价格、未来生日 |
| 权限隔离 | 客户访问 `/admin/orders` 返回 403；A 客户看不到 B 客户的订单 |
| 并发/事务 | 同一宠物重复下单被拒绝，宠物状态不被改坏；超时未支付订单打开订单页时自动回收 |
| 预约规则 | 时段重叠被拒、与已有预约首尾相接则允许、过去时间被拒、非法时间格式被拒 |
| 一致性 | 取消订单后宠物回到在售；`manage.py check` 显示 0 条不一致 |
| 检索 | 上传在售宠物照片能命中自身；已售宠物的图片不会出现在结果里 |
| 图片上传 | 上传入库并生成向量、同图重复上传被哈希拦下、非图片文件被拒、客户上传 403 |

当前 `pytest -q tests` 的结果是 **28 passed**（另有一批用例需要数据库，
连不上 SeekDB 时会 `skip`）。

> 需要数据库的用例会先检测连接，连不上时自动跳过（`pytest.skip`），
> 因此没起 SeekDB 也能跑通不依赖数据库的部分。

> ⚠️ **测试会连真实业务库**（`petstore`），并且只清理自己新建的行与文件 ——
> 用例通过"先记最大 id，只删更大的那些"来隔离，不会动你上传的图片。
> 但如果你想给老师演示一份干净的初始数据，演示前跑 `python manage.py reset`
> （这会删掉你手工录入的宠物和图片）。

---

## 9. 已知限制

1. **Windows 只能用服务器模式**：pyseekdb 的嵌入式模式仅支持 Linux / macOS，
   本项目在 Windows 下通过 Docker 连接，`.env` 里的 `DB_HOST/DB_PORT` 就是为此准备的。
2. **CLIP 权重需要联网首次下载**（约 700 MB），内网环境请提前把模型放到本地再改 `CLIP_MODEL` 为本地路径。
   国内网络可用镜像：`set HF_ENDPOINT=https://hf-mirror.com`；权重已缓存后加 `set HF_HUB_OFFLINE=1` 可跳过联网检查。
3. **演示前先 `python manage.py reset`**：种子里的两笔「待支付」订单按 `NOW()` 生成，
   放过夜会被 15 分钟超时规则自动取消，收款流程就没有可演示的单据了。
4. **支付是演示级实现**：没有接真实支付网关，`确认收款` 由店员操作。
5. 统计页面用实时聚合查询，数据量上了几十万行才会需要考虑预聚合，本课程数据量无需优化。

---

## 10. 文档

| 文件 | 内容 |
| --- | --- |
| `docs/数据库设计文档.md` | 需求分析、ER、关系模式、表结构、约束、索引设计理由、事务设计 |
| `docs/系统功能说明.md` | 角色权限、页面清单、端到端流程、异常处理、任务书要求对照表、演示脚本 |
| `docs/测试记录.md` | 自动化测试、SQL 脚本验证、实机走查、检索效果、缺陷与修复记录 |
| `docs/验收答辩脚本.md` | 20 分钟现场演示时间轴、每个环节的讲稿、12 条高频追问答复 |
| `docs/er.png` | ER 图 |
| `docs/arch.png` | 系统架构（业务库 + 向量集合 + 回表） |
| `docs/search-flow.png` | 以图搜宠物流程图 |
| `docs/shot-*.png` | 9 张实机运行截图（首页、我的订单、宠物台账、图片上传、订单管理、预约、403、统计、以图搜宠物） |
| `sql/01_schema.sql` | 建表语句，每张表都有字段注释 |
| `sql/03_queries.sql` | 验收用的查询与 EXPLAIN |
| `sql/04_smoke.sql` | 状态字段选型（ENUM + 索引缺陷）复现实验 |

配套的实验报告（需求分析、ER、关系模式、测试记录）见课程提交材料。