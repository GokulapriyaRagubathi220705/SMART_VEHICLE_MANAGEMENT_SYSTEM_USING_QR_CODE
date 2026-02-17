from django.urls import path
from . import views

urlpatterns = [
    # ---------------- LOGIN / LOGOUT ----------------
    path("", views.admin_login, name="admin_login"),
    path("logout/", views.admin_logout, name="admin_logout"),
    path("forgot-password/", views.forgot_password, name="forgot_password"),
    path("verify-otp/", views.verify_otp, name="verify_otp"),
    path("reset-password/", views.reset_password, name="reset_password"),

    # ---------------- DASHBOARDS ----------------
    path("super-admin/", views.super_admin_dashboard, name="super_admin_dashboard"),
    path("org-admin/", views.org_admin_dashboard, name="org_admin_dashboard"),
    path("branch-admin/", views.branch_admin_dashboard, name="branch_admin_dashboard"),
    path("transport-dashboard/", views.transport_dashboard, name="transport_dashboard"),
    path("security-dashboard/", views.security_dashboard, name="security_dashboard"),

    # ---------------- ORGANIZATION ADMIN ----------------
    path("create-org-admin/", views.create_organization_admin, name="create_org_admin"),
    path("list-org-admins/", views.list_organization_admins, name="list_org_admins"),
    path("update-org-admin/<int:pk>/", views.update_org_admin, name="update_org_admin"),
    path("delete-org-admin/<int:pk>/", views.delete_org_admin, name="delete_org_admin"),

    # ---------------- ORGANIZATION ADMIN FEATURES ----------------
    path("create-branch-admin/", views.create_branch_admin, name="create_branch_admin"),
    path("list-branch-admins/", views.list_branch_admins, name="list_branch_admins"),
    path("update-branch-admin/<int:pk>/", views.update_branch_admin, name="update_branch_admin"),
    path("delete-branch-admin/<int:pk>/", views.delete_branch_admin, name="delete_branch_admin"),

    # ---------------- ORGANIZATION ADMIN: STAFF MANAGEMENT ----------------
    path("create-staff/", views.create_staff, name="create_staff"),
    path("list-security/", views.list_security, name="list_security"),
    path("update-security/<int:staff_id>/", views.update_security, name="update_security"),
    path("delete-security/<int:staff_id>/", views.delete_security, name="delete_security"),
    path("list-transport/", views.list_transport, name="list_transport"),
    path("update-transport/<int:staff_id>/", views.update_transport, name="update_transport"),
    path("delete-transport/<int:staff_id>/", views.delete_transport, name="delete_transport"),

    # ---------------- BRANCH ADMIN: STAFF MANAGEMENT ----------------
    path("branch/create-staff/", views.create_staff, name="branch_create_staff"),
    path("branch/list-security/", views.branch_list_security, name="branch_list_security"),
    path("branch/update-security/<int:staff_id>/", views.branch_update_security, name="branch_update_security"),
    path("branch/delete-security/<int:staff_id>/", views.branch_delete_security, name="branch_delete_security"),
    path("branch/list-transport/", views.branch_list_transport, name="branch_list_transport"),
    path("branch/update-transport/<int:staff_id>/", views.branch_update_transport, name="branch_update_transport"),
    path("branch/action-on-transport/<int:staff_id>/<str:action>/", views.action_on_transport, name="action_on_transport"),
    path("branch/delete-transport/<int:staff_id>/", views.branch_delete_transport, name="branch_delete_transport"),

    # ---------------- TRANSPORT & SECURITY FEATURES ----------------
    path("register-vehicle/", views.register_vehicle, name="register_vehicle"),
    path("add-owner/", views.add_owner, name="add_owner"),
    path("add-driver/", views.add_driver, name="add_driver"),
    path("add-vehicle-info/", views.add_vehicle_info, name="add_vehicle_info"),
    path("vehicle-list/", views.vehicle_list, name="vehicle_list"),
    path("update-vehicle/<int:vehicle_id>/", views.update_vehicle, name="update_vehicle"),
    path("delete-registered-vehicle/<int:vehicle_id>/", views.delete_registered_vehicle, name="delete_registered_vehicle"),
    path("scan-vehicle/", views.scan_vehicle, name="scan_vehicle"),
    path("guest-register/", views.guest_register, name="guest_register"),
    path("vehicle-entry-exit-list/", views.vehicle_entry_exit_list, name="vehicle_entry_exit_list"),
    path("guest-entry-exit-list/", views.guest_entry_exit_list, name="guest_entry_exit_list"),
    path("transport/registered-entry-exit-list/", views.transport_registered_entry_exit_list, name="transport_registered_entry_exit_list"),
    path("transport/guest-entry-exit-list/", views.transport_guest_entry_exit_list, name="transport_guest_reports"),
    path("transport-drivers/", views.transport_drivers, name="transport_drivers"),
    path("edit-driver/<int:driver_id>/", views.edit_driver, name="edit_driver"),
    path("delete-driver/<int:driver_id>/", views.delete_driver, name="delete_driver"),
    path("transport-owners/", views.transport_owners, name="transport_owners"),
    path("edit-owner/<int:owner_id>/", views.edit_owner, name="edit_owner"),
    path("delete-owner/<int:owner_id>/", views.delete_owner, name="delete_owner"),
    path("transport-vehicles/", views.transport_vehicles, name="transport_vehicles"),
    path("edit-vehicle/<int:vehicle_id>/", views.edit_vehicle_info, name="edit_vehicle_info"),
    path("delete-vehicle/<int:vehicle_id>/", views.delete_vehicle_info, name="delete_vehicle"),
    path("transport/late-reports/", views.transport_late_reports, name="transport_late_reports"),
    path("video-feed/", views.video_feed, name="video_feed"),
    path("check-scan-event/", views.check_scan_event, name="check_scan_event"),
    path("transport-reports/", views.transport_reports, name="transport_reports"),
    path("security-reports/", views.security_reports, name="security_reports"),
]

urlpatterns += [
    path('notifications/mark-as-read/<int:notification_id>/', views.mark_notification_as_read, name='mark_notification_as_read'),
    path('notifications/mark-all-as-read/', views.mark_all_notifications_as_read, name='mark_all_notifications_as_read'),
]
