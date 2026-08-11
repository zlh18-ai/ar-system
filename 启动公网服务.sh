#!/bin/bash
# ============================================================
# [已弃用] 兰州金控应收账款统计系统 - 公网启动脚本
# 原用途：用 localhost.run / localtunnel 内网穿透把本机暴露到公网
# 状态：已下线（需本机常开、地址会变、已被 Render.com 方案取代）
# 正式部署请用「腾讯云」方案，见 腾讯云部署指南.md
#   路径一（推荐）：轻量服务器 + setup_lighthouse.sh 一键部署
# ============================================================

echo "================================================"
echo "  [已弃用] 此脚本使用内网穿透，已下线"
echo "  请改用腾讯云部署（见 腾讯云部署指南.md）"
echo "   路径一：轻量服务器 + setup_lighthouse.sh 一键部署"
echo "================================================"
exit 0

PYTHON="C:/Users/HP/.workbuddy/binaries/python/versions/3.13.12/python.exe"
APP_DIR="C:/Users/HP/WorkBuddy/Claw/应收账款统计系统"

echo "================================================"
echo "  兰州金控应收账款统计系统 - 启动中..."
echo "================================================"
echo ""

# 检查端口5000是否已被占用
if curl -s -o /dev/null -w "%{http_code}" http://localhost:5000/login 2>/dev/null | grep -q "200\|302"; then
    echo "[OK] Flask服务器已在运行"
else
    echo "[启动] 正在启动Flask服务器..."
    cd "$APP_DIR"
    "$PYTHON" run.py > /tmp/flask_server.log 2>&1 &
    sleep 5
    if curl -s -o /dev/null -w "%{http_code}" http://localhost:5000/login 2>/dev/null | grep -q "200\|302"; then
        echo "[OK] Flask服务器启动成功"
    else
        echo "[错误] Flask服务器启动失败，请检查 /tmp/flask_server.log"
        exit 1
    fi
fi

echo ""
echo "[启动] 正在建立公网隧道..."

# 使用localhost.run建立SSH隧道（无需安装，直接使用）
ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 -R 80:localhost:5000 nokey@localhost.run 2>&1 | grep -E "tunneled|lhr.life" &

# 等待获取URL
sleep 8

echo ""
echo "================================================"
echo "  系统已启动！公网访问地址如下："
echo ""
echo "  地址1 (推荐): https://677b2ee757aa36.lhr.life"
echo "  地址2 (备用): https://tough-worms-pick.loca.lt"
echo ""
echo "  管理员账号: 管理员 / 123456"
echo "  投资主体: 金控公司/资管公司/基金公司/担保公司"
echo "           数产公司/财控供应链公司/北京兰州宾馆"
echo "  密码均为: 123456"
echo ""
echo "  注意：本电脑需保持开机状态"
echo "  关闭此窗口将断开公网连接"
echo "================================================"
echo ""
echo "按 Ctrl+C 停止服务"
echo ""

# 保持运行
wait
