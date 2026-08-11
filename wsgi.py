# -*- coding: utf-8 -*-
"""
WSGI入口文件 - 用于生产环境（gunicorn/uwsgi）
云平台通过此文件启动应用
"""
import os
import sys

# 确保项目目录在path中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app, db, init_db

# 生产环境初始化数据库（不会删除已有数据）
init_db()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
