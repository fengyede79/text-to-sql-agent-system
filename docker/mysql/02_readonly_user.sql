-- 为数仓查询链路创建独立的只读账号，防止应用层越权写入或破坏数据
CREATE USER IF NOT EXISTS 'dw_reader'@'%' IDENTIFIED BY 'dw_reader_readonly_123';
GRANT SELECT ON dw.* TO 'dw_reader'@'%';
FLUSH PRIVILEGES;
