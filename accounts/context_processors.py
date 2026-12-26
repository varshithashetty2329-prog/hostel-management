from .models import User


def pending_requests_count(request):
    """Show the live count of pending sign-up requests in the Warden navbar."""
    if (
        request.user.is_authenticated
        and request.user.is_admin_role
    ):
        count = User.objects.filter(
            approval_status=User.ApprovalStatus.PENDING
        ).count()
        return {'pending_requests_count': count}
    return {'pending_requests_count': 0}
