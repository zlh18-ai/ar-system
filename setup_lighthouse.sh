#!/bin/bash
# ============================================================
# 兰州金控应收账款统计系统 - 腾讯云轻量服务器 一键部署脚本
# 适用：腾讯云轻量应用服务器（Ubuntu / 系统镜像）
# 特点：使用 SQLite 数据库，无需单独配置 MySQL，最简单
# 用法：把本脚本和 ar-system-tencent-deploy.zip 一起放到服务器，
#       然后执行：  bash setup_lighthouse.sh
# ============================================================
set -e

INSTALL_DIR=/opt/ar-system
ZIP_NAME=ar-system-tencent-deploy.zip

echo "================================================"
echo "  兰州金控应收账款统计系统 一键部署"
echo "================================================"

# 1. 系统依赖
echo "[1/6] 安装系统依赖（python3 / venv / unzip）..."
apt-get update -y
apt-get install -y python3 python3-venv python3-pip unzip

# 2. 准备目录并解压
echo "[2/6] 解压代码包..."
mkdir -p $INSTALL_DIR
cd $INSTALL_DIR
if [ -f /root/$ZIP_NAME ]; then
  unzip -o -q /root/$ZIP_NAME -d $INSTALL_DIR
elif [ -f ./$ZIP_NAME ]; then
  unzip -o -q ./$ZIP_NAME -d $INSTALL_DIR
else
  echo "✗ 找不到 $ZIP_NAME，请先把它上传到 /root 目录或当前目录"
  exit 1
fi

# 3. 虚拟环境 + 依赖
echo "[3/6] 创建虚拟环境并安装依赖（约1-2分钟）..."
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q

# 4. 初始化数据库（自动建表 + 8个账号）
echo "[4/6] 初始化数据库（SQLite）..."
export FLASK_ENV=production
export SECRET_KEY=lanzhou_jinkong_ar_2026_secret_prod
python -c "from app import init_db; init_db(); print('✓ 数据库初始化完成')"

# 5. 注册为系统服务（开机自启 + 崩溃自动重启）
echo "[5/6] 配置开机自启服务..."
cat > /etc/systemd/system/ar-system.service <<EOF
[Unit]
Description=兰州金控应收账款统计系统
After=network.target

[Service]
Type=simple
WorkingDirectory=$INSTALL_DIR
Environment=FLASK_ENV=production
Environment=SECRET_KEY=lanzhou_jinkong_ar_2026_secret_prod
ExecStart=$INSTALL_DIR/venv/bin/python run.py
Restart=always
User=root

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable ar-system
systemctl start ar-system
sleep 4
systemctl status ar-system --no-pager | head -8 || true

# 6. 开放防火墙端口 5000
echo "[6/6] 开放防火墙端口 5000..."
ufw allow 5000/tcp 2>/dev/null || iptables -I INPUT -p tcp --dport 5000 -j ACCEPT 2>/dev/null || true

# 获取服务器公网IP
PUBLIC_IP=$(curl -s --connect-timeout 5 http://metadata.tencent.com/latest/meta-data/public-ipv4 2>/dev/null || echo "你的服务器IP")
echo ""
echo "================================================"
echo "  ✓ 部署完成！"
echo "  浏览器访问: http://${PUBLIC_IP}:5000"
echo "  管理员账号: 管理员 / 123456"
echo "  投资主体账号: 见指南末尾清单（初始密码均为123456）"
echo "================================================"
echo "提示：之后重启服务器也会自动运行，无需手动启动。"
echo "查看运行状态: systemctl status ar-system"
echo "查看日志:      journalctl -u ar-system -f"
