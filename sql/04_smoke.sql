-- =====================================================================
-- 04_smoke.sql —— 状态字段选型验证：为什么不用 ENUM
--
-- 本项目最初把 pet.status、pet_order.status 等写成 ENUM，建库灌数都成功，
-- 但在 seekdb v1.4.0 上踩到一个隐蔽缺陷：
--
--   ENUM 列一旦建了索引，与字符串字面量做等值/IN 比较就报
--       (1210, 'Invalid argument')
--   同一张表把索引删掉，同样的查询立刻正常。
--   <>、LIKE、>=、BINARY s = 'aa' 这些不走等值索引路径的写法不受影响。
--
-- 而状态列恰恰必须建索引（首页宠物列表、订单列表都按状态过滤），
-- 于是全库状态字段改为 VARCHAR + CHECK，语义等价、索引可用。
--
-- 本脚本可重复执行（临时表自建自删）。A 段用“删掉索引就恢复”证明
-- 触发条件是索引；B 段演示 VARCHAR 方案的正确性。
-- 会主动报错的两条语句放在注释里，避免打断整脚本，可手动粘贴执行。
-- =====================================================================

DROP TABLE IF EXISTS zz_enum_bare;
DROP TABLE IF EXISTS zz_enum_idx;
DROP TABLE IF EXISTS zz_var_idx;

-- ---------------------------------------------------------------------
-- A. ENUM 本身没问题：不建索引时，= 和 IN 都返回正确结果
--    期望：A1 = 1，A2 = 2
-- ---------------------------------------------------------------------
CREATE TABLE zz_enum_bare (
  id  INT PRIMARY KEY,
  s   ENUM('aa', 'bb')
);

INSERT INTO zz_enum_bare (id, s) VALUES (1, 'aa'), (2, 'bb');

SELECT 'A1 ENUM 无索引 等值' AS demo, COUNT(*) AS hit
  FROM zz_enum_bare WHERE s = 'aa';

SELECT 'A2 ENUM 无索引 IN' AS demo, COUNT(*) AS hit
  FROM zz_enum_bare WHERE s IN ('aa', 'bb');

-- ---------------------------------------------------------------------
-- A3 同样的数据，建上索引 -> 手动执行下面这条会报 1210（脚本内跳过）：
--     CREATE TABLE zz_enum_idx (id INT PRIMARY KEY, s ENUM('aa','bb'), KEY idx_s (s));
--     INSERT INTO zz_enum_idx (id, s) VALUES (1,'aa'),(2,'bb');
--     SELECT * FROM zz_enum_idx WHERE s = 'aa';
--       -> ERROR 1210 (HY000): Invalid argument
--
-- A4 造一张带索引的 ENUM 表，然后删掉索引，同一句查询恢复正确（期望 = 1）
-- ---------------------------------------------------------------------
CREATE TABLE zz_enum_idx (
  id  INT PRIMARY KEY,
  s   ENUM('aa', 'bb'),
  KEY idx_s (s)
);

INSERT INTO zz_enum_idx (id, s) VALUES (1, 'aa'), (2, 'bb');

ALTER TABLE zz_enum_idx DROP INDEX idx_s;

SELECT 'A4 ENUM 删掉索引后等值' AS demo, COUNT(*) AS hit
  FROM zz_enum_idx WHERE s = 'aa';

-- ---------------------------------------------------------------------
-- B. VARCHAR + 索引 + CHECK：等值、IN、组合条件、执行计划全部正常
-- ---------------------------------------------------------------------
CREATE TABLE zz_var_idx (
  id     INT PRIMARY KEY,
  s      VARCHAR(8) NOT NULL,
  price  INT NOT NULL,
  KEY idx_s (s),
  KEY idx_sp (s, price),
  CONSTRAINT ck_zz_s CHECK (s IN ('aa', 'bb'))
);

INSERT INTO zz_var_idx (id, s, price) VALUES (1, 'aa', 100), (2, 'bb', 200);

SELECT 'B1 VARCHAR 等值' AS demo, COUNT(*) AS hit FROM zz_var_idx WHERE s = 'aa';
SELECT 'B2 VARCHAR IN'   AS demo, COUNT(*) AS hit FROM zz_var_idx WHERE s IN ('aa', 'bb');
SELECT 'B3 VARCHAR 组合' AS demo, COUNT(*) AS hit
  FROM zz_var_idx WHERE s = 'aa' AND price >= 100;

-- 期望执行计划命中 idx_sp（组合索引最左前缀）
EXPLAIN SELECT id, price FROM zz_var_idx WHERE s = 'aa' AND price >= 100;

-- CHECK 拦住非法状态，手动执行会报 (3819, 'check constraint violated')：
--     INSERT INTO zz_var_idx (id, s, price) VALUES (3, 'cc', 300);

DROP TABLE IF EXISTS zz_var_idx;
DROP TABLE IF EXISTS zz_enum_idx;
DROP TABLE IF EXISTS zz_enum_bare;

-- =====================================================================
-- 结论：状态列需要索引 + 等值/IN 过滤，ENUM 在 v1.4.0 上两条不能兼得，
--       故全库状态字段统一 VARCHAR + CHECK，服务端再做一次白名单校验。
-- =====================================================================