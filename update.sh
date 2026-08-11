#!/bin/bash
# ============================================================
# 兰州金控应收账款统计系统 - 一键更新脚本
# 适用：已用 setup_lighthouse.sh 部署过的腾讯云轻量服务器
# 特点：保留已有 SQLite 数据库，只更新程序文件并重启服务
# 用法：把新的 ar-system-tencent-deploy.zip 传到服务器后，
#       执行：  bash update.sh
# ============================================================
set -e

INSTALL_DIR=/opt/ar-system
ZIP_NAME=ar-system-tencent-deploy.zip

echo "================================================"
echo "  兰州金控应收账款统计系统 一键更新"
echo "================================================"

if [ ! -d "$INSTALL_DIR" ]; then
  echo "✗ 未检测到 $INSTALL_DIR，请先运行 setup_lighthouse.sh 完成首次部署"
  exit 1
fi

cd $INSTALL_DIR

# 1. 定位新的代码包
if [ -f /root/$ZIP_NAME ]; then
  SRC=/root/$ZIP_NAME
elif [ -f ./$ZIP_NAME ]; then
  SRC=./$ZIP_NAME
else
  echo "✗ 找不到 $ZIP_NAME，请先把它上传到 /root 目录或当前目录"
  exit 1
fi

# 2. 备份数据库（防止意外，DB 本就不在 zip 里，理论上不会动到）
echo "[1/4] 备份数据库..."
cp -f ar_system_v2.db ar_system_v2.db.bak 2>/dev/null || echo "（无数据库可备份，初始化后将自动创建）"

# 3. 解压覆盖程序文件（zip 已排除 *.db，原数据库不会丢失）
echo "[2/4] 解压新程序文件..."
unzip -o -q "$SRC" -d $INSTALL_DIR

# 4. 安装可能新增的依赖（已装的会跳过，很快）
echo "[3/4] 更新 Python 依赖..."
source venv/bin/activate
pip install -r requirements.txt -q

# 5. 重启服务（SECRET_KEY 等环境变量保留在 systemd 里，无需重设）
echo "[4/4] 重启服务..."
systemctl restart ar-system
sleep 4
systemctl status ar-system --no-pager | head -8 || true

echo ""
echo "================================================"
echo "  ✓ 更新完成！数据库与账号数据均已保留"
echo "  浏览器访问: http://$(curl -s --connect-timeout 5 http://metadata.tencent.com/latest/meta-data/public-ipv4 2>/dev/null || echo '你的服务器IP'):5000"
echo "================================================"
echo "查看日志: journalctl -u ar-system -f"
echo "如需回滚: 用 ar_system_v2.db.bak 覆盖 ar_system_v2.db 后 systemctl restart ar-system"
