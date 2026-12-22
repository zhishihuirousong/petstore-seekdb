-- =====================================================================
--  智能宠物店管理系统 · 建表脚本
--  DB: seekdb / OceanBase MySQL 兼容模式（UTF-8, InnoDB）
--  用法: mysql -h127.0.0.1 -P2881 -uroot petstore < sql/01_schema.sql
--  说明: 可重复执行（先删后建），仅用于开发环境
--
--  关于状态类字段为什么用 VARCHAR + CHECK 而不是 ENUM：
--    seekdb v1.4.0 上，ENUM 列一旦建了索引，`s = 'aa'` 和 `s IN ('aa','bb')`
--    这类“与字符串字面量做等值/IN 比较”的查询会直接报
--    (1210, 'Invalid argument')；同一张表把索引删掉后同样的查询立刻正常。
--    不等值/IN 的比较（<>、LIKE、>=、BINARY s =）不受影响。
--    状态列必须建索引（首页与订单页都按状态过滤），所以统一改用
--    VARCHAR + CHECK 表达取值范围，语义等价且索引、等值、IN 全正常。
--    复现方法见 sql/04_smoke.sql。
-- =====================================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

DROP VIEW  IF EXISTS v_pet_public;
DROP TABLE IF EXISTS appointment;
DROP TABLE IF EXISTS pet_order;
DROP TABLE IF EXISTS app_user;
DROP TABLE IF EXISTS pet_image;
DROP TABLE IF EXISTS customer;
DROP TABLE IF EXISTS pet;
DROP TABLE IF EXISTS service_item;
DROP TABLE IF EXISTS breed;

SET FOREIGN_KEY_CHECKS = 1;

-- ---------------------------------------------------------------------
-- 1. 品种：宠物分类的字典表
-- ---------------------------------------------------------------------
CREATE TABLE breed (
  breed_id    INT           NOT NULL AUTO_INCREMENT,
  breed_name  VARCHAR(40)   NOT NULL COMMENT '品种名，如 英国短毛猫',
  species     VARCHAR(8)    NOT NULL COMMENT '猫/狗/其他',
  size_level  VARCHAR(8)    NOT NULL DEFAULT '小型' COMMENT '小型/中型/大型',
  care_level  TINYINT       NOT NULL DEFAULT 1 COMMENT '饲养难度 1-5',
  description VARCHAR(255)  NULL COMMENT '品种简介',
  created_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (breed_id),
  UNIQUE KEY uk_breed_name (breed_name),
  KEY idx_breed_species (species, size_level),
  CONSTRAINT ck_breed_care CHECK (care_level BETWEEN 1 AND 5)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='品种';

-- ---------------------------------------------------------------------
-- 2. 宠物：核心业务对象
--    status 是唯一的在售事实来源；价格是当前售价（历史价格见订单快照）
-- ---------------------------------------------------------------------
CREATE TABLE pet (
  pet_id      BIGINT        NOT NULL AUTO_INCREMENT,
  pet_no      VARCHAR(20)   NOT NULL COMMENT '业务编号 PET-2026-0001',
  breed_id    INT           NOT NULL,
  pet_name    VARCHAR(30)   NULL COMMENT '昵称',
  gender      VARCHAR(4)    NOT NULL COMMENT '公/母',
  birth_date  DATE          NULL,
  color       VARCHAR(20)   NULL,
  price       DECIMAL(10,2) NOT NULL COMMENT '当前售价',
  health_note VARCHAR(255)  NULL COMMENT '健康备注（仅店员可见）',
  status      VARCHAR(8)    NOT NULL DEFAULT '在售' COMMENT '在售/已预订/已售/下架',
  intake_date DATE          NOT NULL COMMENT '入店日期',
  version     INT           NOT NULL DEFAULT 0 COMMENT '乐观锁版本号',
  created_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (pet_id),
  UNIQUE KEY uk_pet_no (pet_no),
  KEY idx_pet_breed_status (breed_id, status),
  KEY idx_pet_status_price (status, price),
  KEY idx_pet_status_intake (status, intake_date),
  CONSTRAINT fk_pet_breed FOREIGN KEY (breed_id) REFERENCES breed (breed_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT ck_pet_price CHECK (price >= 0),
  CONSTRAINT ck_pet_status CHECK (status IN ('在售','已预订','已售','下架')),
  CONSTRAINT ck_pet_gender CHECK (gender IN ('公','母'))
  -- 注：birth_date <= 今天 无法写成 CHECK（MySQL 禁止非确定性函数），
  --     该规则由服务端在写入前校验，见 app/admin.py:_validate()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='宠物';

-- ---------------------------------------------------------------------
-- 3. 宠物图片：一只宠物多张图，至多一张主图
--    file_hash 用于去重，同时作为“图片是否变化、要不要重新编码”的依据
-- ---------------------------------------------------------------------
CREATE TABLE pet_image (
  image_id     BIGINT       NOT NULL AUTO_INCREMENT,
  pet_id       BIGINT       NOT NULL,
  file_path    VARCHAR(255) NOT NULL COMMENT '相对 uploads/ 的路径',
  file_hash    CHAR(64)     NOT NULL COMMENT 'SHA-256',
  is_primary   TINYINT(1)   NOT NULL DEFAULT 0,
  embed_status VARCHAR(8)   NOT NULL DEFAULT '待编码' COMMENT '待编码/已编码/失败',
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (image_id),
  UNIQUE KEY uk_img_hash (file_hash),
  KEY idx_img_pet (pet_id, is_primary),
  KEY idx_img_embed (embed_status),
  CONSTRAINT fk_img_pet FOREIGN KEY (pet_id) REFERENCES pet (pet_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='宠物图片';

-- ---------------------------------------------------------------------
-- 4. 客户：业务档案（与登录账号分离）
-- ---------------------------------------------------------------------
CREATE TABLE customer (
  customer_id   BIGINT      NOT NULL AUTO_INCREMENT,
  customer_name VARCHAR(30) NOT NULL,
  phone         VARCHAR(20) NOT NULL,
  gender        VARCHAR(4)  NOT NULL DEFAULT '未知' COMMENT '男/女/未知',
  member_level  TINYINT     NOT NULL DEFAULT 1 COMMENT '会员等级 1-5',
  created_at    DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (customer_id),
  UNIQUE KEY uk_customer_phone (phone),
  CONSTRAINT ck_member_level CHECK (member_level BETWEEN 1 AND 5)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='客户';

-- ---------------------------------------------------------------------
-- 5. 账号：角色决定可见范围；customer_id 为空表示店员/管理员
-- ---------------------------------------------------------------------
CREATE TABLE app_user (
  user_id       BIGINT       NOT NULL AUTO_INCREMENT,
  username      VARCHAR(30)  NOT NULL,
  password_hash VARCHAR(160) NOT NULL COMMENT 'pbkdf2_sha256$iter$salt$hash',
  role          VARCHAR(12)  NOT NULL DEFAULT 'customer' COMMENT 'customer/clerk/admin',
  customer_id   BIGINT       NULL,
  status        VARCHAR(8)   NOT NULL DEFAULT '正常' COMMENT '正常/禁用',
  last_login_at DATETIME     NULL,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id),
  UNIQUE KEY uk_username (username),
  UNIQUE KEY uk_user_customer (customer_id),
  CONSTRAINT fk_user_customer FOREIGN KEY (customer_id) REFERENCES customer (customer_id)
    ON DELETE SET NULL,
  CONSTRAINT ck_user_role CHECK (role IN ('customer','clerk','admin')),
  CONSTRAINT ck_user_status CHECK (status IN ('正常','禁用'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='登录账号';

-- ---------------------------------------------------------------------
-- 6. 订单：客户×宠物的联系实体，携带金额、状态与时间
--    active_pet_id 是关键设计：有效订单取 pet_id，否则为 NULL。
--    MySQL 唯一索引允许多个 NULL，因此“已取消”的历史订单不冲突，
--    而同一只宠物的第二条有效订单必然违唯一键 —— 数据库层杜绝重复销售。
-- ---------------------------------------------------------------------
CREATE TABLE pet_order (
  order_id      BIGINT        NOT NULL AUTO_INCREMENT,
  order_no      VARCHAR(32)   NOT NULL COMMENT '对外单号，同时是提交幂等键',
  customer_id   BIGINT        NOT NULL,
  pet_id        BIGINT        NOT NULL,
  order_type    VARCHAR(8)    NOT NULL DEFAULT '购买' COMMENT '购买/领养',
  amount        DECIMAL(10,2) NOT NULL COMMENT '下单时的价格快照',
  status        VARCHAR(8)    NOT NULL DEFAULT '待支付' COMMENT '待支付/已支付/已完成/已取消',
  active_pet_id BIGINT GENERATED ALWAYS AS (
                  CASE WHEN status IN ('待支付','已支付','已完成') THEN pet_id END
                ) STORED COMMENT '有效订单占位，配合唯一索引防重复销售',
  created_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  paid_at       DATETIME      NULL,
  closed_at     DATETIME      NULL,
  PRIMARY KEY (order_id),
  UNIQUE KEY uk_order_no (order_no),
  UNIQUE KEY uk_active_pet (active_pet_id),
  KEY idx_order_customer (customer_id, created_at),
  KEY idx_order_status (status, created_at),
  CONSTRAINT fk_order_customer FOREIGN KEY (customer_id) REFERENCES customer (customer_id),
  CONSTRAINT fk_order_pet FOREIGN KEY (pet_id) REFERENCES pet (pet_id),
  CONSTRAINT ck_order_amount CHECK (amount >= 0),
  CONSTRAINT ck_order_type CHECK (order_type IN ('购买','领养')),
  CONSTRAINT ck_order_status CHECK (status IN ('待支付','已支付','已完成','已取消'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='宠物订单';

-- ---------------------------------------------------------------------
-- 7. 服务项目：洗护、美容、体检等
-- ---------------------------------------------------------------------
CREATE TABLE service_item (
  service_id   INT           NOT NULL AUTO_INCREMENT,
  service_name VARCHAR(40)   NOT NULL,
  price        DECIMAL(10,2) NOT NULL,
  duration_min SMALLINT      NOT NULL COMMENT '标准时长（分钟）',
  description  VARCHAR(255)  NULL,
  PRIMARY KEY (service_id),
  UNIQUE KEY uk_service_name (service_name),
  CONSTRAINT ck_service_price CHECK (price >= 0),
  CONSTRAINT ck_service_duration CHECK (duration_min > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='服务项目';

-- ---------------------------------------------------------------------
-- 8. 预约：客户 ×（可选宠物）× 服务项目
--    时段冲突在事务内用 SELECT ... FOR UPDATE + idx_appt_slot 判断，
--    status 为 已取消 的记录不占用时段
-- ---------------------------------------------------------------------
CREATE TABLE appointment (
  appointment_id BIGINT      NOT NULL AUTO_INCREMENT,
  customer_id    BIGINT      NOT NULL,
  pet_id         BIGINT      NULL COMMENT '可为空：寄养咨询等不指定宠物',
  service_id     INT         NOT NULL,
  appoint_time   DATETIME    NOT NULL,
  duration_min   SMALLINT    NOT NULL COMMENT '下单时的时长快照',
  status         VARCHAR(8)  NOT NULL DEFAULT '待确认' COMMENT '待确认/已确认/已完成/已取消',
  note           VARCHAR(255) NULL,
  created_at     DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (appointment_id),
  KEY idx_appt_slot (pet_id, appoint_time),
  KEY idx_appt_customer (customer_id, appoint_time),
  KEY idx_appt_status (status, appoint_time),
  CONSTRAINT fk_appt_customer FOREIGN KEY (customer_id) REFERENCES customer (customer_id),
  CONSTRAINT fk_appt_pet FOREIGN KEY (pet_id) REFERENCES pet (pet_id) ON DELETE SET NULL,
  CONSTRAINT fk_appt_service FOREIGN KEY (service_id) REFERENCES service_item (service_id),
  CONSTRAINT ck_appt_status CHECK (status IN ('待确认','已确认','已完成','已取消'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='服务预约';

-- ---------------------------------------------------------------------
-- 9. 公开视图：客户侧只读，隐藏健康备注等内部字段
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_pet_public AS
SELECT p.pet_id,
       p.pet_no,
       p.pet_name,
       p.breed_id,
       b.breed_name,
       b.species,
       b.size_level,
       p.gender,
       p.birth_date,
       p.color,
       p.price,
       p.status,
       p.intake_date,
       -- 没有标记主图时退回最早的一张：主图只是"优先展示"，不是"唯一能展示"。
       -- 删除主图后若忘了补主图，列表页也不会变成空白卡片。
       (SELECT i.file_path
          FROM pet_image i
         WHERE i.pet_id = p.pet_id
         ORDER BY i.is_primary DESC, i.image_id
         LIMIT 1) AS cover_path
  FROM pet p
  JOIN breed b ON b.breed_id = p.breed_id
 WHERE p.status <> '下架';