// ============================================================
// 兰州金控应收账款统计系统 - 全局JS
// ============================================================

$(document).ready(function() {
    // 修改密码
    $('#changePasswordForm').on('submit', function(e) {
        e.preventDefault();
        var newPwd = $('input[name="new_password"]').val();
        var confirmPwd = $('#confirm_password').val();
        if (newPwd !== confirmPwd) {
            alert('两次输入的新密码不一致');
            return;
        }
        $.post('/change_password', $(this).serialize(), function(res) {
            if (res.success) {
                alert(res.message);
                bootstrap.Modal.getInstance($('#changePasswordModal')).hide();
                $('#changePasswordForm')[0].reset();
            } else {
                alert(res.message);
            }
        }).fail(function() {
            alert('请求失败，请重试');
        });
    });

    // 自动关闭alert
    setTimeout(function() {
        $('.alert').fadeTo(500, 0).slideUp(500, function() {
            $(this).remove();
        });
    }, 5000);
});
