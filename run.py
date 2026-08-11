# -*- coding: utf-8 -*-
"""
启动脚本 - 兰州金控应收账款统计系统（月报版）
本地开发模式：python run.py
生产模式：设置 FLASK_ENV=production 环境变量
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app, db, init_db, User

# 生产环境不删除数据库
is_production = os.environ.get('FLASK_ENV') == 'production' or os.environ.get('DATABASE_URL')

if not is_production:
    # 开发模式：仅在主进程删除旧数据库重建
    db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ar_system_v2.db')
    if os.environ.get('WERKZEUG_RUN_MAIN') != 'true':
        if os.path.exists(db_path):
            try:
                os.remove(db_path)
                print('已删除旧数据库（开发模式）')
            except Exception:
                print('数据库文件已存在，跳过删除')

# 初始化数据库（生产环境只创建表和初始用户，不删除数据）
init_db()

with app.app_context():
    users = User.query.all()
    print(f'用户账号 ({len(users)}):')
    for u in users:
        print(f'  {u.username} | {u.role} | {u.entity_name or "-"} | 密码: 123456')

port = int(os.environ.get('PORT', 5000))
debug_mode = not is_production

print('\n' + '=' * 60)
print('  兰州金控应收账款统计系统（月报版）')
print(f'  访问地址: http://0.0.0.0:{port}')
print(f'  运行模式: {"生产" if is_production else "开发"}')
print('  登录时选择填报月份，数据按月隔离')
print('  管理员: 管理员 / 123456')
print('  投资主体: 金控公司/资管公司/基金公司/担保公司')
print('           数产公司/财控供应链公司/北京兰州宾馆')
print('  密码均为: 123456')
print('=' * 60)
print('\n按 Ctrl+C 停止服务器\n')

app.run(host='0.0.0.0', port=port, debug=debug_mode)
