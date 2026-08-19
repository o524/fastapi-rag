-- PGVector 初始化脚本
-- 在数据库首次创建时自动执行

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- 创建全文搜索配置（中文分词用 simple，生产环境建议用 zhparser）
CREATE TEXT SEARCH CONFIGURATION IF NOT EXISTS simple_cn (COPY = simple);
ALTER TEXT SEARCH CONFIGURATION simple_cn
    ALTER MAPPING FOR hword, hword_part, word WITH simple;