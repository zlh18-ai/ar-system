# -*- coding: utf-8 -*-
"""
兰州金控应收账款统计系统 - Web应用
支持多人远程编辑、月报提交审批流程
"""
import os
import json
from datetime import datetime, date
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'lanzhou_jinkong_ar_2026_secret')
# 支持外部数据库URL（云部署用PostgreSQL/MySQL），默认用本地SQLite
db_uri = os.environ.get('DATABASE_URL') or os.environ.get('SQLALCHEMY_DATABASE_URI')
if db_uri:
    # Render.com的PostgreSQL URL以postgres://开头，SQLAlchemy需要postgresql://
    if db_uri.startswith('postgres://'):
        db_uri = db_uri.replace('postgres://', 'postgresql://', 1)
    # 腾讯云CloudBase MySQL默认URL以mysql://开头，需指定pymysql驱动
    elif db_uri.startswith('mysql://'):
        db_uri = db_uri.replace('mysql://', 'mysql+pymysql://', 1)
    app.config['SQLALCHEMY_DATABASE_URI'] = db_uri
else:
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ar_system_v2.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)


# ============================================================
# 自定义模板过滤器
# ============================================================

@app.template_filter('format_money')
def format_money(value):
    if value is None:
        return '0.00'
    try:
        return f'{float(value):,.2f}'
    except (ValueError, TypeError):
        return '0.00'


@app.template_filter('sum_overdue')
def sum_overdue(categories, aging_data, field):
    total = 0
    for cat in categories:
        if cat in aging_data and field in aging_data[cat]:
            total += aging_data[cat][field]
    return round(total, 2)


# ============================================================
# 上下文处理器 - 注入全局模板变量
# ============================================================

@app.context_processor
def inject_globals():
    user = get_current_user()
    pending_count = 0
    current_month = session.get('report_month', datetime.now().strftime('%Y-%m'))
    if user and user.role == 'admin':
        pending_count = Receivable.query.filter_by(status='submitted', report_month=current_month).count()
    elif user:
        pending_count = Receivable.query.filter_by(
            status='submitted', entity=user.entity_name, report_month=current_month
        ).count()
    return {
        'now': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'pending_count': pending_count,
        'current_month': current_month,
        'available_months': get_available_months(),
    }


def get_available_months():
    """生成可选月份列表（前12个月到后2个月）"""
    months = []
    today = datetime.now()
    for i in range(-12, 3):
        y = today.year
        m = today.month + i
        while m <= 0:
            y -= 1
            m += 12
        while m > 12:
            y += 1
            m -= 12
        months.append(f'{y}-{m:02d}')
    months.reverse()  # 最近的在前
    return months


# ============================================================
# 数据模型
# ============================================================

class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # admin / entity
    entity_name = db.Column(db.String(100))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Receivable(db.Model):
    __tablename__ = 'receivables'
    id = db.Column(db.Integer, primary_key=True)
    entity = db.Column(db.String(100), nullable=False)
    report_month = db.Column(db.String(7), nullable=False)  # 月份 YYYY-MM
    investment_type = db.Column(db.String(50))
    contract_no = db.Column(db.String(100))
    customer_name = db.Column(db.String(200))
    contract_date = db.Column(db.String(20))
    overdue_days = db.Column(db.Integer, default=0)
    receivable_amount = db.Column(db.Float, default=0)
    normal_interest = db.Column(db.Float, default=0)
    penalty_interest = db.Column(db.Float, default=0)
    confirmed_amount = db.Column(db.Float, default=0)
    risk_category = db.Column(db.String(20), default='正常')
    is_debt = db.Column(db.String(10), default='否')
    remark = db.Column(db.Text)

    # 状态管理
    status = db.Column(db.String(20), default='draft')
    created_by = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    submitted_at = db.Column(db.DateTime)
    approved_by = db.Column(db.String(100))
    approved_at = db.Column(db.DateTime)
    reject_reason = db.Column(db.Text)


class MonthlyReport(db.Model):
    """月报状态跟踪表 - 每个投资主体每月一条"""
    __tablename__ = 'monthly_reports'
    id = db.Column(db.Integer, primary_key=True)
    entity = db.Column(db.String(100), nullable=False)
    report_month = db.Column(db.String(7), nullable=False)  # YYYY-MM
    status = db.Column(db.String(20), default='not_started')  # not_started/drafting/submitted/approved/rejected
    record_count = db.Column(db.Integer, default=0)
    total_amount = db.Column(db.Float, default=0)
    submitted_at = db.Column(db.DateTime)
    approved_at = db.Column(db.DateTime)
    approved_by = db.Column(db.String(100))
    reject_reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    __table_args__ = (db.UniqueConstraint('entity', 'report_month', name='uq_entity_month'),)


class Customer(db.Model):
    __tablename__ = 'customers'
    id = db.Column(db.Integer, primary_key=True)
    entity = db.Column(db.String(100), nullable=False)
    customer_name = db.Column(db.String(200), nullable=False)
    customer_type = db.Column(db.String(50))
    contact_person = db.Column(db.String(50))
    contact_phone = db.Column(db.String(50))
    address = db.Column(db.String(500))
    remark = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.now)


class OperationLog(db.Model):
    __tablename__ = 'operation_logs'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100))
    action = db.Column(db.String(200))
    detail = db.Column(db.Text)
    ip_address = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.now)


# ============================================================
# 常量定义
# ============================================================

INVESTMENT_TYPES = ['贷款', '担保', '委托贷款', '股权投资', '债券投资', '其他']
RISK_CATEGORIES = ['正常', '关注', '次级', '可疑', '损失']
DEBT_OPTIONS = ['是', '否']
ENTITIES = [
    '金控公司', '资管公司', '基金公司', '担保公司',
    '数产公司', '财控供应链公司', '北京兰州宾馆'
]


# ============================================================
# 辅助函数
# ============================================================

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        if session.get('role') != 'admin':
            flash('需要管理员权限', 'error')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function


def get_current_user():
    if 'user_id' in session:
        return User.query.get(session['user_id'])
    return None


def can_access_entity(entity_name):
    user = get_current_user()
    if not user:
        return False
    if user.role == 'admin':
        return True
    return user.entity_name == entity_name


def get_current_month():
    return session.get('report_month', datetime.now().strftime('%Y-%m'))


def compute_fields(rec):
    total_receivable = (rec.receivable_amount or 0) + (rec.normal_interest or 0) + (rec.penalty_interest or 0)
    unconfirmed_amount = total_receivable - (rec.confirmed_amount or 0)
    overdue_days = rec.overdue_days or 0
    is_overdue = overdue_days > 0

    if overdue_days <= 0:
        aging_category = '未逾期'
    elif overdue_days <= 30:
        aging_category = '30天以内'
    elif overdue_days <= 60:
        aging_category = '31-60天'
    elif overdue_days <= 90:
        aging_category = '61-90天'
    elif overdue_days <= 180:
        aging_category = '91-180天'
    elif overdue_days <= 365:
        aging_category = '181-365天'
    else:
        aging_category = '365天以上'

    if overdue_days <= 0:
        alert_level = '正常'
    elif overdue_days <= 30:
        alert_level = '蓝色预警'
    elif overdue_days <= 90:
        alert_level = '黄色预警'
    elif overdue_days <= 180:
        alert_level = '橙色预警'
    else:
        alert_level = '红色预警'

    return {
        'total_receivable': round(total_receivable, 2),
        'unconfirmed_amount': round(unconfirmed_amount, 2),
        'is_overdue': is_overdue,
        'aging_category': aging_category,
        'alert_level': alert_level,
    }


def log_operation(action, detail=''):
    user = get_current_user()
    log = OperationLog(
        username=user.username if user else 'unknown',
        action=action,
        detail=detail,
        ip_address=request.remote_addr or ''
    )
    db.session.add(log)
    db.session.commit()


def update_monthly_report_status(entity, report_month):
    """更新月报状态"""
    records = Receivable.query.filter_by(entity=entity, report_month=report_month).all()
    if not records:
        status = 'not_started'
    elif all(r.status == 'approved' for r in records):
        status = 'approved'
    elif all(r.status == 'submitted' for r in records):
        status = 'submitted'
    elif any(r.status == 'rejected' for r in records):
        status = 'rejected'
    elif any(r.status == 'submitted' for r in records):
        status = 'submitted'
    else:
        status = 'drafting'

    total = sum(compute_fields(r)['total_receivable'] for r in records)

    report = MonthlyReport.query.filter_by(entity=entity, report_month=report_month).first()
    if not report:
        report = MonthlyReport(entity=entity, report_month=report_month)
        db.session.add(report)
    report.status = status
    report.record_count = len(records)
    report.total_amount = round(total, 2)
    db.session.commit()


# ============================================================
# 路由 - 认证
# ============================================================

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


@app.route('/health')
def health():
    return jsonify({'status': 'ok'}), 200


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        report_month = request.form.get('report_month', datetime.now().strftime('%Y-%m'))

        user = User.query.filter_by(username=username).first()
        if user and user.is_active and user.check_password(password):
            session['user_id'] = user.id
            session['username'] = user.username
            session['role'] = user.role
            session['entity_name'] = user.entity_name or ''
            session['report_month'] = report_month
            log_operation('登录', f'用户 {username} 登录系统，填报月份: {report_month}')
            return redirect(url_for('dashboard'))
        flash('用户名或密码错误', 'error')
    return render_template('login.html', entities=ENTITIES,
                           available_months=get_available_months(),
                           default_month=datetime.now().strftime('%Y-%m'))


@app.route('/logout')
def logout():
    log_operation('退出', f'用户 {session.get("username", "")} 退出系统')
    session.clear()
    return redirect(url_for('login'))


@app.route('/set_month', methods=['POST'])
@login_required
def set_month():
    month = request.form.get('report_month', '')
    if month:
        session['report_month'] = month
        log_operation('切换月份', f'切换到 {month}')
    return redirect(request.referrer or url_for('dashboard'))


@app.route('/change_password', methods=['POST'])
@login_required
def change_password():
    old_pwd = request.form.get('old_password', '')
    new_pwd = request.form.get('new_password', '')
    user = get_current_user()
    if not user.check_password(old_pwd):
        return jsonify({'success': False, 'message': '原密码错误'})
    if len(new_pwd) < 6:
        return jsonify({'success': False, 'message': '新密码至少6位'})
    user.set_password(new_pwd)
    db.session.commit()
    log_operation('修改密码', f'用户 {user.username} 修改了密码')
    return jsonify({'success': True, 'message': '密码修改成功'})


# ============================================================
# 路由 - 仪表盘
# ============================================================

@app.route('/dashboard')
@login_required
def dashboard():
    user = get_current_user()
    current_month = get_current_month()

    query = Receivable.query.filter_by(status='approved', report_month=current_month)
    if user.role != 'admin':
        query = query.filter_by(entity=user.entity_name)
    records = query.all()

    total_amount = 0
    total_interest = 0
    total_penalty = 0
    total_confirmed = 0
    total_unconfirmed = 0
    overdue_count = 0
    overdue_amount = 0
    entity_stats = {}
    aging_stats = {'未逾期': 0, '30天以内': 0, '31-60天': 0, '61-90天': 0, '91-180天': 0, '181-365天': 0, '365天以上': 0}
    alert_stats = {'正常': 0, '蓝色预警': 0, '黄色预警': 0, '橙色预警': 0, '红色预警': 0}

    for rec in records:
        c = compute_fields(rec)
        total = c['total_receivable']
        total_amount += rec.receivable_amount or 0
        total_interest += rec.normal_interest or 0
        total_penalty += rec.penalty_interest or 0
        total_confirmed += rec.confirmed_amount or 0
        total_unconfirmed += c['unconfirmed_amount']
        if c['is_overdue']:
            overdue_count += 1
            overdue_amount += total
        entity_stats[rec.entity] = entity_stats.get(rec.entity, 0) + total
        aging_stats[c['aging_category']] = aging_stats.get(c['aging_category'], 0) + total
        alert_stats[c['alert_level']] = alert_stats.get(c['alert_level'], 0) + 1

    stats = {
        'total_records': len(records),
        'total_amount': round(total_amount, 2),
        'total_interest': round(total_interest, 2),
        'total_penalty': round(total_penalty, 2),
        'total_receivable': round(total_amount + total_interest + total_penalty, 2),
        'total_confirmed': round(total_confirmed, 2),
        'total_unconfirmed': round(total_unconfirmed, 2),
        'overdue_count': overdue_count,
        'overdue_amount': round(overdue_amount, 2),
        'collection_rate': round(total_confirmed / (total_amount + total_interest + total_penalty) * 100, 2) if (total_amount + total_interest + total_penalty) > 0 else 0,
    }

    # 月报状态概览
    monthly_reports = []
    if user.role == 'admin':
        reports = MonthlyReport.query.filter_by(report_month=current_month).all()
    else:
        reports = MonthlyReport.query.filter_by(report_month=current_month, entity=user.entity_name).all()
    for r in reports:
        monthly_reports.append({
            'entity': r.entity,
            'status': r.status,
            'record_count': r.record_count,
            'total_amount': r.total_amount,
            'submitted_at': r.submitted_at.strftime('%Y-%m-%d %H:%M') if r.submitted_at else '',
            'approved_at': r.approved_at.strftime('%Y-%m-%d %H:%M') if r.approved_at else '',
        })

    pending_count = Receivable.query.filter_by(status='submitted', report_month=current_month)
    if user.role != 'admin':
        pending_count = pending_count.filter_by(entity=user.entity_name)
    pending_count = pending_count.count()

    draft_count = Receivable.query.filter_by(
        status='draft', created_by=user.username, report_month=current_month
    ).count()

    return render_template('dashboard.html',
                           stats=stats,
                           entity_stats=entity_stats,
                           aging_stats=aging_stats,
                           alert_stats=alert_stats,
                           pending_count=pending_count,
                           draft_count=draft_count,
                           monthly_reports=monthly_reports,
                           current_month=current_month,
                           user=user)


# ============================================================
# 路由 - 应收账款明细
# ============================================================

@app.route('/receivables')
@login_required
def receivables():
    user = get_current_user()
    current_month = get_current_month()
    status_filter = request.args.get('status', '')
    entity_filter = request.args.get('entity', '')

    query = Receivable.query.filter_by(report_month=current_month)
    if user.role != 'admin':
        query = query.filter_by(entity=user.entity_name)
    elif entity_filter:
        query = query.filter_by(entity=entity_filter)

    if status_filter:
        query = query.filter_by(status=status_filter)

    records = query.order_by(Receivable.created_at.desc()).all()

    result = []
    for rec in records:
        c = compute_fields(rec)
        result.append({
            'id': rec.id,
            'entity': rec.entity,
            'report_month': rec.report_month,
            'investment_type': rec.investment_type,
            'contract_no': rec.contract_no,
            'customer_name': rec.customer_name,
            'contract_date': rec.contract_date,
            'overdue_days': rec.overdue_days,
            'receivable_amount': rec.receivable_amount,
            'normal_interest': rec.normal_interest,
            'penalty_interest': rec.penalty_interest,
            'confirmed_amount': rec.confirmed_amount,
            'total_receivable': c['total_receivable'],
            'unconfirmed_amount': c['unconfirmed_amount'],
            'is_overdue': c['is_overdue'],
            'aging_category': c['aging_category'],
            'alert_level': c['alert_level'],
            'risk_category': rec.risk_category,
            'is_debt': rec.is_debt,
            'remark': rec.remark,
            'status': rec.status,
            'created_by': rec.created_by,
            'created_at': rec.created_at.strftime('%Y-%m-%d %H:%M') if rec.created_at else '',
            'submitted_at': rec.submitted_at.strftime('%Y-%m-%d %H:%M') if rec.submitted_at else '',
            'approved_by': rec.approved_by,
            'approved_at': rec.approved_at.strftime('%Y-%m-%d %H:%M') if rec.approved_at else '',
            'reject_reason': rec.reject_reason,
        })

    return render_template('receivables.html',
                           records=result,
                           user=user,
                           entities=ENTITIES,
                           investment_types=INVESTMENT_TYPES,
                           risk_categories=RISK_CATEGORIES,
                           debt_options=DEBT_OPTIONS,
                           status_filter=status_filter,
                           entity_filter=entity_filter,
                           current_month=current_month)


@app.route('/receivables/add', methods=['POST'])
@login_required
def receivables_add():
    user = get_current_user()
    current_month = get_current_month()
    entity = user.entity_name if user.role != 'admin' else request.form.get('entity', '')

    rec = Receivable(
        entity=entity,
        report_month=current_month,
        investment_type=request.form.get('investment_type', ''),
        contract_no=request.form.get('contract_no', ''),
        customer_name=request.form.get('customer_name', ''),
        contract_date=request.form.get('contract_date', ''),
        overdue_days=int(request.form.get('overdue_days', 0) or 0),
        receivable_amount=float(request.form.get('receivable_amount', 0) or 0),
        normal_interest=float(request.form.get('normal_interest', 0) or 0),
        penalty_interest=float(request.form.get('penalty_interest', 0) or 0),
        confirmed_amount=float(request.form.get('confirmed_amount', 0) or 0),
        risk_category=request.form.get('risk_category', '正常'),
        is_debt=request.form.get('is_debt', '否'),
        remark=request.form.get('remark', ''),
        status='draft',
        created_by=user.username,
    )
    db.session.add(rec)
    db.session.commit()
    update_monthly_report_status(entity, current_month)
    log_operation('新增应收账款', f'月份: {current_month}, 合同编号: {rec.contract_no}, 客户: {rec.customer_name}')
    flash(f'记录已添加（{current_month}月报，草稿状态），请提交后等待审批', 'success')
    return redirect(url_for('receivables'))


@app.route('/receivables/edit', methods=['POST'])
@login_required
def receivables_edit():
    user = get_current_user()
    rec_id = request.form.get('id')
    rec = Receivable.query.get(rec_id)
    if not rec:
        return jsonify({'success': False, 'message': '记录不存在'})

    if not can_access_entity(rec.entity):
        return jsonify({'success': False, 'message': '无权操作'})

    if rec.status in ('submitted', 'approved'):
        return jsonify({'success': False, 'message': '已提交或已审批的记录不可直接编辑，如需修改请先驳回或联系管理员'})

    if user.role == 'admin' and request.form.get('entity'):
        rec.entity = request.form.get('entity')

    rec.investment_type = request.form.get('investment_type', '')
    rec.contract_no = request.form.get('contract_no', '')
    rec.customer_name = request.form.get('customer_name', '')
    rec.contract_date = request.form.get('contract_date', '')
    rec.overdue_days = int(request.form.get('overdue_days', 0) or 0)
    rec.receivable_amount = float(request.form.get('receivable_amount', 0) or 0)
    rec.normal_interest = float(request.form.get('normal_interest', 0) or 0)
    rec.penalty_interest = float(request.form.get('penalty_interest', 0) or 0)
    rec.confirmed_amount = float(request.form.get('confirmed_amount', 0) or 0)
    rec.risk_category = request.form.get('risk_category', '正常')
    rec.is_debt = request.form.get('is_debt', '否')
    rec.remark = request.form.get('remark', '')
    rec.updated_at = datetime.now()
    db.session.commit()
    update_monthly_report_status(rec.entity, rec.report_month)
    log_operation('编辑应收账款', f'ID: {rec_id}, 合同: {rec.contract_no}')
    flash('记录已更新', 'success')
    return redirect(url_for('receivables'))


@app.route('/receivables/delete/<int:rec_id>', methods=['POST'])
@login_required
def receivables_delete(rec_id):
    user = get_current_user()
    rec = Receivable.query.get(rec_id)
    if not rec:
        flash('记录不存在', 'error')
        return redirect(url_for('receivables'))

    if not can_access_entity(rec.entity):
        flash('无权操作', 'error')
        return redirect(url_for('receivables'))

    if rec.status == 'approved' and user.role != 'admin':
        flash('已审批记录不可删除，请联系管理员', 'error')
        return redirect(url_for('receivables'))

    entity = rec.entity
    month = rec.report_month
    db.session.delete(rec)
    db.session.commit()
    update_monthly_report_status(entity, month)
    log_operation('删除应收账款', f'ID: {rec_id}, 合同: {rec.contract_no}')
    flash('记录已删除', 'success')
    return redirect(url_for('receivables'))


# ============================================================
# 路由 - 提交管理
# ============================================================

@app.route('/receivables/submit', methods=['POST'])
@login_required
def receivables_submit():
    user = get_current_user()
    current_month = get_current_month()
    rec_ids = request.form.getlist('rec_ids')

    if not rec_ids:
        query = Receivable.query.filter_by(
            status='draft', created_by=user.username, report_month=current_month
        )
        if user.role != 'admin':
            query = query.filter_by(entity=user.entity_name)
        records = query.all()
    else:
        records = Receivable.query.filter(Receivable.id.in_(rec_ids)).all()

    count = 0
    entity_set = set()
    for rec in records:
        if rec.status == 'draft' and can_access_entity(rec.entity):
            rec.status = 'submitted'
            rec.submitted_at = datetime.now()
            count += 1
            entity_set.add(rec.entity)

    db.session.commit()
    for entity in entity_set:
        update_monthly_report_status(entity, current_month)
        # 更新月报提交时间
        report = MonthlyReport.query.filter_by(entity=entity, report_month=current_month).first()
        if report and not report.submitted_at:
            report.submitted_at = datetime.now()
            db.session.commit()

    log_operation('提交应收账款', f'月份: {current_month}, 提交了 {count} 条记录')
    flash(f'已提交 {count} 条记录（{current_month}月报），等待管理员审批', 'success')
    return redirect(url_for('receivables'))


@app.route('/submissions')
@login_required
def submissions():
    user = get_current_user()
    current_month = get_current_month()

    base_filter = {'report_month': current_month}
    if user.role == 'admin':
        pending = Receivable.query.filter_by(status='submitted', **base_filter).order_by(Receivable.submitted_at.desc()).all()
        approved = Receivable.query.filter_by(status='approved', **base_filter).order_by(Receivable.approved_at.desc()).limit(50).all()
        rejected = Receivable.query.filter_by(status='rejected', **base_filter).order_by(Receivable.updated_at.desc()).limit(50).all()
    else:
        pending = Receivable.query.filter_by(status='submitted', entity=user.entity_name, **base_filter).order_by(Receivable.submitted_at.desc()).all()
        approved = Receivable.query.filter_by(status='approved', entity=user.entity_name, **base_filter).order_by(Receivable.approved_at.desc()).limit(50).all()
        rejected = Receivable.query.filter_by(status='rejected', entity=user.entity_name, **base_filter).order_by(Receivable.updated_at.desc()).limit(50).all()

    def fmt(rec):
        c = compute_fields(rec)
        return {
            'id': rec.id,
            'entity': rec.entity,
            'report_month': rec.report_month,
            'contract_no': rec.contract_no,
            'customer_name': rec.customer_name,
            'investment_type': rec.investment_type,
            'contract_date': rec.contract_date,
            'overdue_days': rec.overdue_days,
            'receivable_amount': rec.receivable_amount,
            'normal_interest': rec.normal_interest,
            'penalty_interest': rec.penalty_interest,
            'confirmed_amount': rec.confirmed_amount,
            'total_receivable': c['total_receivable'],
            'risk_category': rec.risk_category,
            'remark': rec.remark,
            'created_by': rec.created_by,
            'created_at': rec.created_at.strftime('%Y-%m-%d %H:%M') if rec.created_at else '',
            'submitted_at': rec.submitted_at.strftime('%Y-%m-%d %H:%M') if rec.submitted_at else '',
            'approved_by': rec.approved_by,
            'approved_at': rec.approved_at.strftime('%Y-%m-%d %H:%M') if rec.approved_at else '',
            'reject_reason': rec.reject_reason,
        }

    return render_template('submissions.html',
                           pending=[fmt(r) for r in pending],
                           approved=[fmt(r) for r in approved],
                           rejected=[fmt(r) for r in rejected],
                           current_month=current_month,
                           user=user)


@app.route('/submissions/approve/<int:rec_id>', methods=['POST'])
@admin_required
def submissions_approve(rec_id):
    rec = Receivable.query.get(rec_id)
    if not rec:
        return jsonify({'success': False, 'message': '记录不存在'})
    if rec.status != 'submitted':
        return jsonify({'success': False, 'message': '该记录不在待审批状态'})

    rec.status = 'approved'
    rec.approved_by = session.get('username')
    rec.approved_at = datetime.now()
    rec.reject_reason = None
    db.session.commit()
    update_monthly_report_status(rec.entity, rec.report_month)
    log_operation('审批通过', f'ID: {rec_id}, 合同: {rec.contract_no}, 月份: {rec.report_month}')
    return jsonify({'success': True, 'message': '已审批通过'})


@app.route('/submissions/approve_all', methods=['POST'])
@admin_required
def submissions_approve_all():
    current_month = get_current_month()
    rec_ids = request.form.getlist('rec_ids')
    if rec_ids:
        records = Receivable.query.filter(
            Receivable.id.in_(rec_ids), Receivable.status == 'submitted'
        ).all()
    else:
        records = Receivable.query.filter_by(status='submitted', report_month=current_month).all()

    count = 0
    entity_set = set()
    for rec in records:
        rec.status = 'approved'
        rec.approved_by = session.get('username')
        rec.approved_at = datetime.now()
        rec.reject_reason = None
        count += 1
        entity_set.add((rec.entity, rec.report_month))

    db.session.commit()
    for entity, month in entity_set:
        update_monthly_report_status(entity, month)
        report = MonthlyReport.query.filter_by(entity=entity, report_month=month).first()
        if report:
            report.approved_at = datetime.now()
            report.approved_by = session.get('username')
            db.session.commit()

    log_operation('批量审批通过', f'月份: {current_month}, 批量审批了 {count} 条记录')
    return jsonify({'success': True, 'message': f'已批量审批 {count} 条记录'})


@app.route('/submissions/reject/<int:rec_id>', methods=['POST'])
@admin_required
def submissions_reject(rec_id):
    rec = Receivable.query.get(rec_id)
    if not rec:
        return jsonify({'success': False, 'message': '记录不存在'})
    if rec.status != 'submitted':
        return jsonify({'success': False, 'message': '该记录不在待审批状态'})

    reason = request.form.get('reason', '')
    rec.status = 'rejected'
    rec.approved_by = session.get('username')
    rec.approved_at = datetime.now()
    rec.reject_reason = reason
    db.session.commit()
    update_monthly_report_status(rec.entity, rec.report_month)
    report = MonthlyReport.query.filter_by(entity=rec.entity, report_month=rec.report_month).first()
    if report:
        report.reject_reason = reason
        db.session.commit()
    log_operation('审批驳回', f'ID: {rec_id}, 合同: {rec.contract_no}, 原因: {reason}')
    return jsonify({'success': True, 'message': '已驳回'})


@app.route('/submissions/resubmit/<int:rec_id>', methods=['POST'])
@login_required
def submissions_resubmit(rec_id):
    user = get_current_user()
    rec = Receivable.query.get(rec_id)
    if not rec:
        return jsonify({'success': False, 'message': '记录不存在'})
    if rec.status != 'rejected':
        return jsonify({'success': False, 'message': '只能重新提交被驳回的记录'})
    if not can_access_entity(rec.entity):
        return jsonify({'success': False, 'message': '无权操作'})

    rec.status = 'submitted'
    rec.submitted_at = datetime.now()
    rec.reject_reason = None
    rec.approved_by = None
    rec.approved_at = None
    db.session.commit()
    update_monthly_report_status(rec.entity, rec.report_month)
    log_operation('重新提交', f'ID: {rec_id}, 合同: {rec.contract_no}')
    return jsonify({'success': True, 'message': '已重新提交'})


@app.route('/submissions/revoke_approved/<int:rec_id>', methods=['POST'])
@admin_required
def submissions_revoke(rec_id):
    rec = Receivable.query.get(rec_id)
    if not rec:
        return jsonify({'success': False, 'message': '记录不存在'})
    if rec.status != 'approved':
        return jsonify({'success': False, 'message': '只能撤销已审批的记录'})

    rec.status = 'draft'
    rec.approved_by = None
    rec.approved_at = None
    rec.submitted_at = None
    db.session.commit()
    update_monthly_report_status(rec.entity, rec.report_month)
    log_operation('撤销审批', f'ID: {rec_id}, 合同: {rec.contract_no}')
    return jsonify({'success': True, 'message': '已撤销，退回草稿状态'})


# ============================================================
# 路由 - 月报总览（管理员）
# ============================================================

@app.route('/monthly_report')
@login_required
def monthly_report():
    user = get_current_user()
    current_month = get_current_month()

    # 获取所有投资主体在当前月份的月报状态
    report_map = {}
    reports = MonthlyReport.query.filter_by(report_month=current_month).all()
    for r in reports:
        report_map[r.entity] = r

    # 构建完整列表（包括未开始的）
    report_list = []
    for entity in ENTITIES:
        r = report_map.get(entity)
        if r:
            report_list.append({
                'entity': entity,
                'status': r.status,
                'record_count': r.record_count,
                'total_amount': r.total_amount,
                'submitted_at': r.submitted_at.strftime('%Y-%m-%d %H:%M') if r.submitted_at else '',
                'approved_at': r.approved_at.strftime('%Y-%m-%d %H:%M') if r.approved_at else '',
                'approved_by': r.approved_by or '',
                'reject_reason': r.reject_reason or '',
            })
        else:
            # 检查是否有草稿数据
            draft_count = Receivable.query.filter_by(
                entity=entity, report_month=current_month
            ).count()
            report_list.append({
                'entity': entity,
                'status': 'drafting' if draft_count > 0 else 'not_started',
                'record_count': draft_count,
                'total_amount': 0,
                'submitted_at': '',
                'approved_at': '',
                'approved_by': '',
                'reject_reason': '',
            })

    # 统计
    status_counts = {'not_started': 0, 'drafting': 0, 'submitted': 0, 'approved': 0, 'rejected': 0}
    for r in report_list:
        status_counts[r['status']] = status_counts.get(r['status'], 0) + 1

    return render_template('monthly_report.html',
                           report_list=report_list,
                           status_counts=status_counts,
                           current_month=current_month,
                           user=user)


# ============================================================
# 路由 - 账龄分析
# ============================================================

@app.route('/aging')
@login_required
def aging():
    user = get_current_user()
    current_month = get_current_month()

    query = Receivable.query.filter_by(status='approved', report_month=current_month)
    if user.role != 'admin':
        query = query.filter_by(entity=user.entity_name)
    records = query.all()

    aging_categories = ['未逾期', '30天以内', '31-60天', '61-90天', '91-180天', '181-365天', '365天以上']
    aging_data = {cat: {'count': 0, 'amount': 0, 'interest': 0, 'penalty': 0, 'total': 0, 'confirmed': 0, 'unconfirmed': 0}
                  for cat in aging_categories}

    cross_data = {}
    for entity in ENTITIES:
        cross_data[entity] = {cat: 0 for cat in aging_categories}

    for rec in records:
        c = compute_fields(rec)
        cat = c['aging_category']
        if cat in aging_data:
            aging_data[cat]['count'] += 1
            aging_data[cat]['amount'] += rec.receivable_amount or 0
            aging_data[cat]['interest'] += rec.normal_interest or 0
            aging_data[cat]['penalty'] += rec.penalty_interest or 0
            aging_data[cat]['total'] += c['total_receivable']
            aging_data[cat]['confirmed'] += rec.confirmed_amount or 0
            aging_data[cat]['unconfirmed'] += c['unconfirmed_amount']
        if rec.entity in cross_data:
            cross_data[rec.entity][cat] += c['total_receivable']

    for cat in aging_data:
        for k in aging_data[cat]:
            if k != 'count':
                aging_data[cat][k] = round(aging_data[cat][k], 2)
    for entity in cross_data:
        for cat in cross_data[entity]:
            cross_data[entity][cat] = round(cross_data[entity][cat], 2)

    return render_template('aging.html',
                           aging_data=aging_data,
                           aging_categories=aging_categories,
                           cross_data=cross_data,
                           entities=ENTITIES,
                           current_month=current_month,
                           user=user)


# ============================================================
# 路由 - 欠款汇总
# ============================================================

@app.route('/summary')
@login_required
def summary():
    user = get_current_user()
    current_month = get_current_month()

    query = Receivable.query.filter_by(status='approved', report_month=current_month)
    if user.role != 'admin':
        query = query.filter_by(entity=user.entity_name)
    records = query.all()

    customer_summary = {}
    type_summary = {}
    risk_summary = {}
    entity_summary = {}

    for rec in records:
        c = compute_fields(rec)
        total = c['total_receivable']

        for summary_dict, key, label in [
            (customer_summary, rec.customer_name or '未知', rec.customer_name or '未知'),
            (type_summary, rec.investment_type or '未分类', rec.investment_type or '未分类'),
            (risk_summary, rec.risk_category or '未分类', rec.risk_category or '未分类'),
            (entity_summary, rec.entity or '未知', rec.entity or '未知'),
        ]:
            if key not in summary_dict:
                summary_dict[key] = {
                    'label': label,
                    'count': 0, 'receivable_amount': 0, 'normal_interest': 0,
                    'penalty_interest': 0, 'total': 0, 'confirmed': 0, 'unconfirmed': 0
                }
            summary_dict[key]['count'] += 1
            summary_dict[key]['receivable_amount'] += rec.receivable_amount or 0
            summary_dict[key]['normal_interest'] += rec.normal_interest or 0
            summary_dict[key]['penalty_interest'] += rec.penalty_interest or 0
            summary_dict[key]['total'] += total
            summary_dict[key]['confirmed'] += rec.confirmed_amount or 0
            summary_dict[key]['unconfirmed'] += c['unconfirmed_amount']

    for sd in [customer_summary, type_summary, risk_summary, entity_summary]:
        for k in sd:
            for field in ['receivable_amount', 'normal_interest', 'penalty_interest', 'total', 'confirmed', 'unconfirmed']:
                sd[k][field] = round(sd[k][field], 2)

    customer_list = sorted(customer_summary.values(), key=lambda x: x['total'], reverse=True)
    type_list = sorted(type_summary.values(), key=lambda x: x['total'], reverse=True)
    risk_list = sorted(risk_summary.values(), key=lambda x: x['total'], reverse=True)
    entity_list = sorted(entity_summary.values(), key=lambda x: x['total'], reverse=True)

    return render_template('summary.html',
                           customer_list=customer_list,
                           type_list=type_list,
                           risk_list=risk_list,
                           entity_list=entity_list,
                           current_month=current_month,
                           user=user)


# ============================================================
# 路由 - 逾期预警
# ============================================================

@app.route('/overdue')
@login_required
def overdue():
    user = get_current_user()
    current_month = get_current_month()

    query = Receivable.query.filter_by(status='approved', report_month=current_month)
    if user.role != 'admin':
        query = query.filter_by(entity=user.entity_name)
    records = query.all()

    alert_levels = ['红色预警', '橙色预警', '黄色预警', '蓝色预警', '正常']
    alert_data = {level: {'count': 0, 'amount': 0} for level in alert_levels}
    overdue_records = []

    for rec in records:
        c = compute_fields(rec)
        alert_data[c['alert_level']]['count'] += 1
        alert_data[c['alert_level']]['amount'] += c['total_receivable']

        if c['is_overdue']:
            overdue_records.append({
                'id': rec.id,
                'entity': rec.entity,
                'contract_no': rec.contract_no,
                'customer_name': rec.customer_name,
                'investment_type': rec.investment_type,
                'contract_date': rec.contract_date,
                'overdue_days': rec.overdue_days,
                'receivable_amount': rec.receivable_amount,
                'normal_interest': rec.normal_interest,
                'penalty_interest': rec.penalty_interest,
                'total_receivable': c['total_receivable'],
                'confirmed_amount': rec.confirmed_amount,
                'unconfirmed_amount': c['unconfirmed_amount'],
                'aging_category': c['aging_category'],
                'alert_level': c['alert_level'],
                'risk_category': rec.risk_category,
                'remark': rec.remark,
            })

    for level in alert_data:
        alert_data[level]['amount'] = round(alert_data[level]['amount'], 2)

    overdue_records.sort(key=lambda x: x['overdue_days'], reverse=True)

    return render_template('overdue.html',
                           alert_data=alert_data,
                           overdue_records=overdue_records,
                           current_month=current_month,
                           user=user)


# ============================================================
# 路由 - 客户信息
# ============================================================

@app.route('/customers')
@login_required
def customers():
    user = get_current_user()
    query = Customer.query
    if user.role != 'admin':
        query = query.filter_by(entity=user.entity_name)
    records = query.order_by(Customer.created_at.desc()).all()

    return render_template('customers.html',
                           records=records,
                           user=user,
                           entities=ENTITIES)


@app.route('/customers/add', methods=['POST'])
@login_required
def customers_add():
    user = get_current_user()
    entity = user.entity_name if user.role != 'admin' else request.form.get('entity', '')

    cust = Customer(
        entity=entity,
        customer_name=request.form.get('customer_name', ''),
        customer_type=request.form.get('customer_type', ''),
        contact_person=request.form.get('contact_person', ''),
        contact_phone=request.form.get('contact_phone', ''),
        address=request.form.get('address', ''),
        remark=request.form.get('remark', ''),
    )
    db.session.add(cust)
    db.session.commit()
    log_operation('新增客户信息', f'客户: {cust.customer_name}')
    flash('客户信息已添加', 'success')
    return redirect(url_for('customers'))


@app.route('/customers/edit', methods=['POST'])
@login_required
def customers_edit():
    user = get_current_user()
    cust_id = request.form.get('id')
    cust = Customer.query.get(cust_id)
    if not cust:
        flash('记录不存在', 'error')
        return redirect(url_for('customers'))

    if not can_access_entity(cust.entity):
        flash('无权操作', 'error')
        return redirect(url_for('customers'))

    if user.role == 'admin' and request.form.get('entity'):
        cust.entity = request.form.get('entity')

    cust.customer_name = request.form.get('customer_name', '')
    cust.customer_type = request.form.get('customer_type', '')
    cust.contact_person = request.form.get('contact_person', '')
    cust.contact_phone = request.form.get('contact_phone', '')
    cust.address = request.form.get('address', '')
    cust.remark = request.form.get('remark', '')
    db.session.commit()
    log_operation('编辑客户信息', f'ID: {cust_id}')
    flash('客户信息已更新', 'success')
    return redirect(url_for('customers'))


@app.route('/customers/delete/<int:cust_id>', methods=['POST'])
@login_required
def customers_delete(cust_id):
    cust = Customer.query.get(cust_id)
    if not cust:
        flash('记录不存在', 'error')
        return redirect(url_for('customers'))

    if not can_access_entity(cust.entity):
        flash('无权操作', 'error')
        return redirect(url_for('customers'))

    db.session.delete(cust)
    db.session.commit()
    log_operation('删除客户信息', f'ID: {cust_id}')
    flash('客户信息已删除', 'success')
    return redirect(url_for('customers'))


# ============================================================
# 路由 - 使用说明
# ============================================================

@app.route('/help')
@login_required
def help_page():
    user = get_current_user()
    return render_template('help.html', user=user)


# ============================================================
# 路由 - 用户管理（管理员）
# ============================================================

@app.route('/users')
@admin_required
def users():
    users_list = User.query.order_by(User.id).all()
    return render_template('users.html', users=users_list, entities=ENTITIES, user=get_current_user())


@app.route('/users/add', methods=['POST'])
@admin_required
def users_add():
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '123456')
    role = request.form.get('role', 'entity')
    entity_name = request.form.get('entity_name', '')

    if not username:
        flash('用户名不能为空', 'error')
        return redirect(url_for('users'))

    if User.query.filter_by(username=username).first():
        flash('用户名已存在', 'error')
        return redirect(url_for('users'))

    user = User(username=username, role=role, entity_name=entity_name if role == 'entity' else None)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    log_operation('新增用户', f'用户名: {username}, 角色: {role}')
    flash(f'用户 {username} 已添加，初始密码: {password}', 'success')
    return redirect(url_for('users'))


@app.route('/users/edit/<int:user_id>', methods=['POST'])
@admin_required
def users_edit(user_id):
    user = User.query.get(user_id)
    if not user:
        flash('用户不存在', 'error')
        return redirect(url_for('users'))

    user.role = request.form.get('role', user.role)
    user.entity_name = request.form.get('entity_name', '') if user.role == 'entity' else None
    user.is_active = request.form.get('is_active') == 'on'

    new_password = request.form.get('new_password', '').strip()
    if new_password:
        user.set_password(new_password)

    db.session.commit()
    log_operation('编辑用户', f'用户ID: {user_id}, 用户名: {user.username}')
    flash('用户信息已更新', 'success')
    return redirect(url_for('users'))


@app.route('/users/delete/<int:user_id>', methods=['POST'])
@admin_required
def users_delete(user_id):
    if user_id == session.get('user_id'):
        flash('不能删除当前登录用户', 'error')
        return redirect(url_for('users'))

    user = User.query.get(user_id)
    if not user:
        flash('用户不存在', 'error')
        return redirect(url_for('users'))

    if user.username == '管理员':
        flash('不能删除超级管理员', 'error')
        return redirect(url_for('users'))

    db.session.delete(user)
    db.session.commit()
    log_operation('删除用户', f'用户ID: {user_id}, 用户名: {user.username}')
    flash('用户已删除', 'success')
    return redirect(url_for('users'))


# ============================================================
# 路由 - 操作日志（管理员）
# ============================================================

@app.route('/logs')
@admin_required
def logs():
    page = request.args.get('page', 1, type=int)
    pagination = OperationLog.query.order_by(OperationLog.created_at.desc()).paginate(
        page=page, per_page=50, error_out=False
    )
    return render_template('logs.html', logs=pagination.items, pagination=pagination, user=get_current_user())


# ============================================================
# 初始化数据库
# ============================================================

def init_db():
    with app.app_context():
        db.create_all()

        if User.query.count() == 0:
            admin = User(username='管理员', role='admin')
            admin.set_password('123456')
            db.session.add(admin)

            for entity in ENTITIES:
                user = User(username=entity, role='entity', entity_name=entity)
                user.set_password('123456')
                db.session.add(user)

            db.session.commit()
            print(f'数据库初始化完成，创建了 {User.query.count()} 个用户')


if __name__ == '__main__':
    init_db()
    port = int(os.environ.get('PORT', 5000))
    is_prod = os.environ.get('FLASK_ENV') == 'production' or os.environ.get('DATABASE_URL')
    print('=' * 60)
    print('  兰州金控应收账款统计系统（月报版）')
    print(f'  访问地址: http://0.0.0.0:{port}')
    print(f'  运行模式: {"生产" if is_prod else "开发"}')
    print('  管理员账号: 管理员 / 123456')
    print('  投资主体账号: 金控公司 / 123456 (同理其他)')
    print('  登录时选择填报月份，数据按月隔离')
    print('=' * 60)
    app.run(host='0.0.0.0', port=port, debug=not is_prod)
