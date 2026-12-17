-- =====================================================================
--  关键查询样例（验收时逐条演示）
--  用法: mysql -h127.0.0.1 -P2881 -uroot petstore < sql/03_queries.sql
-- =====================================================================

-- ---------------------------------------------------------------------
-- Q1 普通单表查询：在售宠物按入店时间倒序
--    命中 idx_pet_status_intake (status, intake_date)
-- ---------------------------------------------------------------------
SELECT pet_no, pet_name, price, status, intake_date
  FROM pet
 WHERE status = '在售'
 ORDER BY intake_date DESC
 LIMIT 12;

EXPLAIN SELECT pet_no, pet_name, price, status, intake_date
          FROM pet
         WHERE status = '在售'
         ORDER BY intake_date DESC
         LIMIT 12;

-- ---------------------------------------------------------------------
-- Q2 多表关联：订单 + 客户 + 宠物 + 品种（四表 JOIN）
-- ---------------------------------------------------------------------
SELECT o.order_no,
       c.customer_name,
       c.phone,
       p.pet_no,
       b.breed_name,
       p.pet_name,
       o.amount,
       o.status,
       o.created_at
  FROM pet_order o
  JOIN customer c ON c.customer_id = o.customer_id
  JOIN pet p      ON p.pet_id = o.pet_id
  JOIN breed b    ON b.breed_id = p.breed_id
 WHERE o.status IN ('待支付', '已支付')
 ORDER BY o.created_at DESC;

-- ---------------------------------------------------------------------
-- Q3 聚合统计：各品种在售数量、均价、最高价
-- ---------------------------------------------------------------------
SELECT b.species,
       b.breed_name,
       COUNT(*)                                   AS total_cnt,
       SUM(p.status = '在售')                     AS on_sale_cnt,
       ROUND(AVG(CASE WHEN p.status = '在售' THEN p.price END), 2) AS avg_price,
       MAX(p.price)                               AS max_price
  FROM pet p
  JOIN breed b ON b.breed_id = p.breed_id
 GROUP BY b.breed_id, b.species, b.breed_name
 HAVING COUNT(*) >= 1
 ORDER BY on_sale_cnt DESC, avg_price DESC;

-- ---------------------------------------------------------------------
-- Q4 聚合 + 排序：客户消费 TOP 5（只统计真实成交）
-- ---------------------------------------------------------------------
SELECT c.customer_name,
       c.phone,
       c.member_level,
       COUNT(*)      AS orders_cnt,
       SUM(o.amount) AS total_amount
  FROM pet_order o
  JOIN customer c ON c.customer_id = o.customer_id
 WHERE o.status IN ('已支付', '已完成')
 GROUP BY c.customer_id, c.customer_name, c.phone, c.member_level
 ORDER BY total_amount DESC
 LIMIT 5;

-- ---------------------------------------------------------------------
-- Q5 索引验证：按宠物编号精确查找，命中 uk_pet_no
-- ---------------------------------------------------------------------
EXPLAIN SELECT * FROM pet WHERE pet_no = 'PET-2026-0003';

-- 按客户查订单，命中 idx_order_customer (customer_id, created_at)
EXPLAIN SELECT order_no, amount, status
          FROM pet_order
         WHERE customer_id = 1
         ORDER BY created_at DESC;

-- ---------------------------------------------------------------------
-- Q6 数据一致性自检：订单状态与宠物状态必须匹配，应为 0 行
-- ---------------------------------------------------------------------
SELECT o.order_no, o.status AS order_status, p.status AS pet_status
  FROM pet_order o
  JOIN pet p ON p.pet_id = o.pet_id
 WHERE (o.status = '待支付'             AND p.status <> '已预订')
    OR (o.status IN ('已支付','已完成') AND p.status <> '已售');

-- 唯一索引兜底：同一只宠物只允许一条有效订单
SELECT pet_id, COUNT(*) AS active_orders
  FROM pet_order
 WHERE status IN ('待支付', '已支付', '已完成')
 GROUP BY pet_id
HAVING active_orders > 1;

-- ---------------------------------------------------------------------
-- Q7 事务演示（命令行手工执行，观察前后变化）
-- ---------------------------------------------------------------------
-- 终端 A：
--   START TRANSACTION;
--   SELECT status FROM pet WHERE pet_id = 1 FOR UPDATE;   -- 看到 '在售'
--   UPDATE pet SET status = '已预订' WHERE pet_id = 1;
--   -- 先不提交
-- 终端 B：
--   START TRANSACTION;
--   SELECT status FROM pet WHERE pet_id = 1 FOR UPDATE;   -- 被阻塞，等待 A 提交
-- 终端 A 执行 COMMIT 后，B 立刻读到 '已预订'，随即回滚。
-- 这演示了行锁 + 事务隔离如何避免同一只宠物被卖两次。