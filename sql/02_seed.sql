-- =====================================================================
--  智能宠物店管理系统 · 初始化数据（由 scripts/make_seed.py 生成，请勿手改）
--  演示口令：admin/Admin@123  clerk01/Clerk@123  cust01~cust06/Cust@123
-- =====================================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;
TRUNCATE TABLE appointment;
TRUNCATE TABLE pet_order;
TRUNCATE TABLE app_user;
TRUNCATE TABLE pet_image;
TRUNCATE TABLE customer;
TRUNCATE TABLE pet;
TRUNCATE TABLE service_item;
TRUNCATE TABLE breed;
SET FOREIGN_KEY_CHECKS = 1;

-- 下面 8 张表的写入放在同一个事务里：要么全部生效，要么全部回滚，
-- 避免中途失败留下“有宠物没图片”“有订单没客户”的半成品数据。
START TRANSACTION;

-- 1. 品种
INSERT INTO breed (breed_id, breed_name, species, size_level, care_level, description) VALUES
  (1, '英国短毛猫', '猫', '小型', 2, '圆脸厚毛、性格温和，适合公寓饲养；掉毛较多需常梳。'),
  (2, '布偶猫', '猫', '中型', 3, '蓝眼长毛、性格粘人，需每日梳毛并注意肠胃。'),
  (3, '中华田园猫', '猫', '小型', 1, '体质强健、适应力强，是性价比最高的家养猫。'),
  (4, '金毛寻回犬', '狗', '大型', 2, '温顺亲人、服从性好，需要每天充足运动。'),
  (5, '柯基犬', '狗', '小型', 2, '短腿长身、活泼爱叫，注意保护腰椎、控制体重。'),
  (6, '比熊犬', '狗', '小型', 3, '白色卷毛、几乎不掉毛，但需定期美容修剪。'),
  (7, '拉布拉多寻回犬', '狗', '大型', 2, '嗅觉灵敏、性格稳定，常被选作工作犬。'),
  (8, '荷兰垂耳兔', '其他', '小型', 2, '安静温顺，怕热，需控温并保证干草供应。');

-- 2. 宠物（status 与订单状态保持业务一致）
INSERT INTO pet (pet_id, pet_no, breed_id, pet_name, gender, birth_date, color, price, health_note, status, intake_date) VALUES
  (1, 'PET-2026-0001', 1, '蓝胖', '公', '2025-04-12', '蓝灰', 3800, '已完成两针疫苗，轻微泪痕', '在售', '2026-09-20'),
  (2, 'PET-2026-0002', 1, '银月', '母', '2025-06-01', '银白渐变', 4200, '疫苗齐全，性格安静', '在售', '2026-09-25'),
  (3, 'PET-2026-0003', 2, '海苔', '母', '2025-03-18', '海豹双色', 8800, '血统证书齐全，眼睛无分泌物', '在售', '2026-10-02'),
  (4, 'PET-2026-0004', 2, '蓝莓', '公', '2025-05-09', '蓝双色', 7600, '已绝育，需控制体重', '已预订', '2026-10-08'),
  (5, 'PET-2026-0005', 3, '小橘', '公', '2025-08-15', '橘白', 800, '已驱虫，亲人不怕生', '在售', '2026-10-12'),
  (6, 'PET-2026-0006', 3, '奶牛', '母', '2025-07-20', '黑白', 600, '已驱虫，略有应激需适应期', '在售', '2026-10-15'),
  (7, 'PET-2026-0007', 4, '大黄', '公', '2024-11-05', '金黄', 4500, '髋关节正常，已训练坐下', '已售', '2026-09-10'),
  (8, 'PET-2026-0008', 4, '金妹', '母', '2025-01-22', '浅金', 4800, '疫苗齐全，性格活泼', '在售', '2026-10-20'),
  (9, 'PET-2026-0009', 5, '短腿', '公', '2025-02-14', '三色', 5200, '腰椎 X 光正常', '在售', '2026-10-22'),
  (10, 'PET-2026-0010', 5, '布丁', '母', '2025-04-30', '黄白', 5600, '轻微泪痕，已用药', '已预订', '2026-10-25'),
  (11, 'PET-2026-0011', 6, '棉花', '母', '2025-06-18', '纯白', 3600, '已美容，耳道清洁', '在售', '2026-11-01'),
  (12, 'PET-2026-0012', 6, '汤圆', '公', '2025-05-25', '纯白', 3400, '已绝育，皮肤无异常', '已售', '2026-10-05'),
  (13, 'PET-2026-0013', 7, '阿布', '公', '2024-12-12', '米白', 5800, '服从性训练已完成基础科目', '在售', '2026-11-05'),
  (14, 'PET-2026-0014', 7, '黑豆', '母', '2025-03-03', '黑', 6000, '疫苗齐全，需大量运动', '在售', '2026-11-08'),
  (15, 'PET-2026-0015', 8, '雪球', '母', '2025-09-09', '白', 480, '已适应干草，牙齿正常', '在售', '2026-11-12'),
  (16, 'PET-2026-0016', 8, '灰灰', '公', '2025-08-08', '灰', 520, '轻微腹泻，观察中暂不展示', '下架', '2026-11-15');

-- 3. 宠物图片（每只一张主图；file_hash 与磁盘文件一致，便于判断是否需重新编码）
INSERT INTO pet_image (pet_id, file_path, file_hash, is_primary, embed_status) VALUES
  (1, 'seed/pet-01.png', '098a9b7061a0015430b37996e08f334e6f14ebdc5ae34ed31f98a83c2af72431', 1, '待编码'),
  (2, 'seed/pet-02.png', '8053d9fab1da2e38021845583e9375311ca7225684b035494f288fd95ef059ff', 1, '待编码'),
  (3, 'seed/pet-03.png', '7dc9a47a28a8ee3875e88adfdf5588dec5f68286e98b56cbf88dd6561de814b3', 1, '待编码'),
  (4, 'seed/pet-04.png', '4b7ebcac34dca9c7c5fbd62a69dc2bcf9668c5c1468cdf2882421f0c4a0dd126', 1, '待编码'),
  (5, 'seed/pet-05.png', '96915e99ad4a0dfd6f5ff9b47b0129635febca237c33eebcc7e22abfe89b86aa', 1, '待编码'),
  (6, 'seed/pet-06.png', '2aa0034486db8df511d7c47f17dbb4e8d7c0f3e6678f56c91f2512f511e76ca5', 1, '待编码'),
  (7, 'seed/pet-07.png', 'c24d97f42b4360f77a5813779030a35202f9609268e4d372bb5c06877559a565', 1, '待编码'),
  (8, 'seed/pet-08.png', '96d96bb644cc43840c31a4b3ea90d4e7cfe442adaac47ea7b19ff1283af77b9c', 1, '待编码'),
  (9, 'seed/pet-09.png', '8ee25c70da4a2e332ffd407a8c8d6f672d6fb5483338dcd0f78f4633bb4cfd22', 1, '待编码'),
  (10, 'seed/pet-10.png', '22e5718b3dd752c18da41367fa9dc95f5317b908883fb4deb5687328d8511694', 1, '待编码'),
  (11, 'seed/pet-11.png', '7dad76d45f09a0a70ba897b791aafdd345a8a0c2f6bedd40d627f38db9106be7', 1, '待编码'),
  (12, 'seed/pet-12.png', '87f2622b92e8ad8b8a456381809d3283671bf960eb69f68766b79b96fea56143', 1, '待编码'),
  (13, 'seed/pet-13.png', '5a62862ee9dbbb485cea6c75ec9e2d7358212fee14310f2fb187cf40575f0eb5', 1, '待编码'),
  (14, 'seed/pet-14.png', '67df90462ccec08cb6ee3cb89455278aa1c61e1a2b4bb19d64af364d30695f7d', 1, '待编码'),
  (15, 'seed/pet-15.png', '45379fd10f7b73a5f078cd3e460ccd30af878fd9fa527d5612908a2db59ee48a', 1, '待编码'),
  (16, 'seed/pet-16.png', '90cebbf241218c7d528331379a596492e7b6a33c8380d68a5eb1c7561dc5ef46', 1, '待编码');

-- 4. 客户
INSERT INTO customer (customer_id, customer_name, phone, gender, member_level) VALUES
  (1, '张伟', '13800000001', '男', 3),
  (2, '李娜', '13800000002', '女', 2),
  (3, '王强', '13800000003', '男', 5),
  (4, '刘敏', '13800000004', '女', 1),
  (5, '陈晨', '13800000005', '女', 4),
  (6, '赵磊', '13800000006', '男', 2);

-- 5. 账号（口令为 pbkdf2_sha256 哈希，不存明文）
INSERT INTO app_user (username, password_hash, role, customer_id) VALUES
  ('admin', 'pbkdf2_sha256$260000$183f7e24bc09ce90$864d3bc0fb60a630a13c47074323015f67021e8ade2316b2496b74bb64a1c9fa', 'admin', NULL),
  ('clerk01', 'pbkdf2_sha256$260000$dff4cf035517ba64$346b6cbeb1b46178ab20ac07c68da412a1ccf740e0dc23a420e7770514d9d4c3', 'clerk', NULL),
  ('cust01', 'pbkdf2_sha256$260000$03267f9b8ec875f9$847be114dbfa03e246f5cff07cf01914df87e660fd4375044ac926fd731c73ad', 'customer', 1),
  ('cust02', 'pbkdf2_sha256$260000$e597c8289d440311$2e0e14dea4a9ac823d575d5390f01a66dae0c2d99a037de1ecefacda88b37837', 'customer', 2),
  ('cust03', 'pbkdf2_sha256$260000$bfc6350aa0dd5a11$859660f9a4061c7aa5f294341759937b51b32b431322ba6ecdcc7545c0ea4f85', 'customer', 3),
  ('cust04', 'pbkdf2_sha256$260000$9f9fac25da68b91c$1ed26f3d1023feac0846686475f1c49ce344bce5401e17a54487018e96ad79b1', 'customer', 4),
  ('cust05', 'pbkdf2_sha256$260000$157f91ff4f9134d8$a37df40977f21024624d5fac9960ff3ba8267ca19f070e05807cb4cc0fabba3d', 'customer', 5),
  ('cust06', 'pbkdf2_sha256$260000$693cd935078957a4$7ffbd91c91917920cc0a6f81fae4a44d798475959354ac2c5bfc4305d05f6faf', 'customer', 6);

-- 6. 服务项目
INSERT INTO service_item (service_id, service_name, price, duration_min, description) VALUES
  (1, '基础洗护', 128, 60, '洗澡、吹干、基础梳毛'),
  (2, '精致美容', 268, 120, '洗护 + 造型修剪 + 指甲护理'),
  (3, '宠物寄养（每日）', 80, 1440, '含两餐与两次遛放'),
  (4, '健康体检', 198, 45, '体温、口腔、皮肤与基础血液检查'),
  (5, '上门喂养', 60, 30, '喂食换水、清理猫砂，可拍视频反馈'),
  (6, '训犬体验课', 300, 90, '一对一随行、定点如厕训练');

-- 7. 订单（active_pet_id 由生成列自动维护，这里不写）
INSERT INTO pet_order (order_id, order_no, customer_id, pet_id, order_type, amount, status, created_at, paid_at, closed_at) VALUES
  (1, 'PO20261214093001', 1, 4, '购买', 7600, '待支付', NOW() - INTERVAL 5 MINUTE, NULL, NULL),
  (2, 'PO20261215081202', 2, 10, '购买', 5600, '待支付', NOW() - INTERVAL 6 MINUTE, NULL, NULL),
  (3, 'PO20261120103003', 3, 7, '购买', 4500, '已完成', '2026-11-20 10:30:00', '2026-11-20 11:05:00', '2026-11-21 16:20:00'),
  (4, 'PO20261205141504', 4, 12, '购买', 3400, '已支付', '2026-12-05 14:15:00', '2026-12-05 14:40:00', NULL),
  (5, 'PO20261211092005', 5, 16, '购买', 520, '已取消', '2026-12-11 09:20:00', NULL, '2026-12-11 10:02:00'),
  (6, 'PO20261212175006', 6, 5, '购买', 800, '已取消', '2026-12-12 17:50:00', NULL, '2026-12-12 18:15:00');

-- 8. 预约
INSERT INTO appointment (appointment_id, customer_id, pet_id, service_id, appoint_time, duration_min, status, note) VALUES
  (1, 1, 1, 1, '2026-12-18 10:00:00', 60, '待确认', '猫咪怕吹风，请调低风速'),
  (2, 2, 3, 2, '2026-12-19 14:30:00', 120, '已确认', '需要修剪脚底毛'),
  (3, 3, NULL, 3, '2026-12-20 09:00:00', 1440, '待确认', '出差三天，自带猫粮'),
  (4, 4, 12, 4, '2026-12-16 15:00:00', 45, '已完成', '常规体检');

COMMIT;

-- 9. 自检：订单状态与宠物状态是否一致（应全部为 0 行）
SELECT o.order_no, o.status AS order_status, p.status AS pet_status
  FROM pet_order o JOIN pet p ON p.pet_id = o.pet_id
 WHERE (o.status = '待支付'  AND p.status <> '已预订')
    OR (o.status IN ('已支付', '已完成') AND p.status <> '已售');
