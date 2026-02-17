from datetime import datetime, timedelta
import re
import random
import string

import cv2
import time
import numpy as np
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, StreamingHttpResponse, JsonResponse, HttpResponseRedirect
from django.contrib import messages 
from .models import Organization, Branch, Staff, Vehicle, VehicleLog, VehicleOwner, Driver, VehicleInfo, GuestVehicle
from django.db.models import Q, Count
from django.db.models.functions import ExtractHour
from django.utils import timezone
import qrcode
import uuid
import base64
from io import BytesIO
from django.core.files import File
from django.core.cache import cache
from django.core.mail import send_mail
from django.urls import reverse
from .models import Notification
from django.conf import settings

# ------------------ ADMIN LOGIN ------------------
def admin_login(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')

        # 0. Check Super Admin (Hardcoded)
        if username == 'gokulapriya' and password == '12345678':
            request.session['admin_type'] = 'super'
            return redirect('super_admin_dashboard')

        # 1. Check Organization Admin
        # Model is Organization, field is organisation_admin_name
        org_admin = Organization.objects.filter(organisation_admin_name=username).first()
        if org_admin and org_admin.password == password:
            request.session['admin_type'] = 'org'
            request.session['org_id'] = org_admin.org_id
            request.session['org_logo'] = org_admin.logo.url if org_admin.logo else ''
            request.session['org_name'] = org_admin.org_name
            request.session['admin_name'] = org_admin.organisation_admin_name
            return redirect('org_admin_dashboard')

        # 2. Check Branch Admin
        # Model is Branch, field is branch_admin_name
        # Since names might not be unique, iterate to find the matching password
        branch_admins = Branch.objects.filter(branch_admin_name=username)
        for branch_admin in branch_admins:
            if branch_admin.password == password:
                request.session['admin_type'] = 'branch'
                request.session['branch_id'] = branch_admin.branch_id
                request.session['org_id'] = branch_admin.organization.org_id
                request.session['admin_name'] = branch_admin.branch_admin_name
                request.session['profile_picture'] = branch_admin.profile_picture.url if branch_admin.profile_picture else ''
                return redirect('branch_admin_dashboard')

        # 3. Check Transport Staff
        # Model is Staff, role is 'transport'
        transport_staff = Staff.objects.filter(name=username, role='transport').first()
        if transport_staff and transport_staff.password == password:
            request.session['admin_type'] = 'transport'
            request.session['staff_id'] = transport_staff.id
            request.session['branch_id'] = transport_staff.branch.branch_id
            request.session['org_id'] = transport_staff.branch.organization.org_id
            request.session['admin_name'] = transport_staff.name
            return redirect('transport_dashboard')

        # 4. Check Security Staff
        # Model is Staff, role is 'security'
        security_staff = Staff.objects.filter(name=username, role='security').first()
        if security_staff and security_staff.password == password:
            request.session['admin_type'] = 'security'
            request.session['staff_id'] = security_staff.id
            request.session['branch_id'] = security_staff.branch.branch_id
            request.session['org_id'] = security_staff.branch.organization.org_id
            request.session['admin_name'] = security_staff.name
            return redirect('security_dashboard')

        return render(request, 'admins_login.html', {'error': 'Invalid Username or Password'})

    return render(request, 'admins_login.html')
          

def admin_logout(request):
    request.session.flush()
    return redirect("admin_login")

from django.template.loader import render_to_string
from django.core.mail import EmailMultiAlternatives

# Forgot Password Views
def forgot_password(request):
    if request.method == 'POST':
        import json
        data = json.loads(request.body)
        email = data.get('email')

        # Check if email exists in any admin model
        admin = None
        admin_type = None

        # Check Organization Admin
        org_admin = Organization.objects.filter(email=email, active=1).first()
        if org_admin:
            admin = org_admin
            admin_type = 'org'

        # Check Branch Admin
        if not admin:
            branch_admin = Branch.objects.filter(email=email, active=1).first()
            if branch_admin:
                admin = branch_admin
                admin_type = 'branch'

        # Check Staff
        if not admin:
            staff = Staff.objects.filter(email=email, active=1).first()
            if staff:
                admin = staff
                admin_type = 'staff'

        if admin:
            # Generate OTP
            otp = ''.join(random.choices(string.digits, k=6))
            # Store OTP in session or cache (using cache for simplicity)
            cache.set(f'otp_{email}', otp, timeout=300)  # 5 minutes

            # Get user name based on admin type
            user_name = ""
            if admin_type == 'org':
                user_name = admin.organisation_admin_name
            elif admin_type == 'branch':
                user_name = admin.branch_admin_name
            elif admin_type == 'staff':
                user_name = admin.name

            # Send email
            subject = 'Password Reset OTP'
            from_email = settings.EMAIL_HOST_USER
            recipient_list = [email]

            # Plain text message
            text_content = f'Your OTP for password reset is: {otp}. It will expire in 5 minutes.'

            # HTML message
            html_content = render_to_string('password_reset_email.html', {'otp': otp, 'user_name': user_name})

            try:
                msg = EmailMultiAlternatives(subject, text_content, from_email, recipient_list)
                msg.attach_alternative(html_content, "text/html")
                msg.send()
                return JsonResponse({'success': True})
            except Exception as e:
                return JsonResponse({'success': False, 'message': str(e)})
        else:
            return JsonResponse({'success': False, 'message': 'Email not found'})

    return JsonResponse({'success': False})

def verify_otp(request):
    if request.method == 'POST':
        import json
        data = json.loads(request.body)
        email = data.get('email')
        otp = data.get('otp')

        stored_otp = cache.get(f'otp_{email}')
        if stored_otp and stored_otp == otp:
            cache.set(f'verified_{email}', True, timeout=300)  # Mark as verified for 5 minutes
            return JsonResponse({'success': True})
        else:
            return JsonResponse({'success': False})

    return JsonResponse({'success': False})

def reset_password(request):
    if request.method == 'POST':
        import json
        data = json.loads(request.body)
        email = data.get('email')
        new_password = data.get('new_password')

        verified = cache.get(f'verified_{email}')
        if not verified:
            return JsonResponse({'success': False, 'message': 'OTP not verified'})

        # Update password in the appropriate model
        admin = None

        # Check Organization Admin
        org_admin = Organization.objects.filter(email=email, active=1).first()
        if org_admin:
            org_admin.password = new_password
            org_admin.save()
            admin = org_admin

        # Check Branch Admin
        if not admin:
            branch_admin = Branch.objects.filter(email=email, active=1).first()
            if branch_admin:
                branch_admin.password = new_password
                branch_admin.save()
                admin = branch_admin

        # Check Staff
        if not admin:
            staff = Staff.objects.filter(email=email, active=1).first()
            if staff:
                staff.password = new_password
                staff.save()
                admin = staff

        if admin:
            # Clear cache
            cache.delete(f'otp_{email}')
            cache.delete(f'verified_{email}')
            return JsonResponse({'success': True})
        else:
            return JsonResponse({'success': False, 'message': 'Admin not found'})

    return JsonResponse({'success': False})

# ------------------ DASHBOARDS ------------------
def super_admin_dashboard(request):
    if request.session.get("admin_type") != "super":
        return redirect("admin_login")

    # Filter Parameters
    branch_id_filter = request.GET.get('branch_id', '').strip()
    start_date = request.GET.get('start_date', '').strip()
    end_date = request.GET.get('end_date', '').strip()
    scan_type_filter = request.GET.get('scan_type', 'both')

    # Parse dates if provided
    parsed_start_date = None
    parsed_end_date = None
    if start_date:
        try:
            parsed_start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_start_date = None
    if end_date:
        try:
            parsed_end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_end_date = None

    # Ensure end_date is not before start_date
    if parsed_start_date and parsed_end_date and parsed_end_date < parsed_start_date:
        parsed_end_date = parsed_start_date

    # Guest Filter Parameters
    guest_start_date = request.GET.get('guest_start_date', '').strip()
    guest_end_date = request.GET.get('guest_end_date', '').strip()
    guest_status = request.GET.get('guest_status', 'both')

    # Parse guest dates if provided
    parsed_guest_start_date = None
    parsed_guest_end_date = None
    if guest_start_date:
        try:
            parsed_guest_start_date = datetime.strptime(guest_start_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_guest_start_date = None
    if guest_end_date:
        try:
            parsed_guest_end_date = datetime.strptime(guest_end_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_guest_end_date = None

    # Ensure guest end_date is not before start_date
    if parsed_guest_start_date and parsed_guest_end_date and parsed_guest_end_date < parsed_guest_start_date:
        parsed_guest_end_date = parsed_guest_start_date

    # Fallback: Use main date filter for guests if guest filter is not set
    if not parsed_guest_start_date and parsed_start_date:
        parsed_guest_start_date = parsed_start_date
    if not parsed_guest_end_date and parsed_end_date:
        parsed_guest_end_date = parsed_end_date

    # 1. Global Statistics
    total_orgs = Organization.objects.filter(active=1).count()
    total_branches = Branch.objects.filter(active=1).count()
    total_staff = Staff.objects.filter(active=1).count()
    total_vehicles = Vehicle.objects.filter(active=1).count()

    today = timezone.now().date()
    today = timezone.localdate()
    total_entries_today = VehicleLog.objects.filter(scan_type='entry', timestamp__date=today).count()
    total_exits_today = VehicleLog.objects.filter(scan_type='exit', timestamp__date=today).count()
    total_guest_entries_today = VehicleLog.objects.filter(scan_type='entry', vehicle_type='guest', timestamp__date=today).count()
    total_guest_exits_today = VehicleLog.objects.filter(scan_type='exit', vehicle_type='guest', timestamp__date=today).count()

    # 2. Hierarchical Data Construction
    # Fetch active organizations
    organizations = Organization.objects.filter(active=1).order_by('org_name')

    # Open flags for tabs
    open_logs = bool(start_date or end_date)
    open_guests = bool(guest_start_date or guest_end_date)
    open_collapse = bool(open_logs or open_guests)

    # If branch_id_filter is provided, filter to only that branch
    if branch_id_filter:
        matching_branches = Branch.objects.filter(branch_id=branch_id_filter, active=1)
        if matching_branches.exists():
            org_ids = matching_branches.values_list('organization', flat=True)
            organizations = Organization.objects.filter(id__in=org_ids, active=1).order_by('org_name')
            open_collapse = True  # Ensure the branch is expanded
        else:
            organizations = []

    org_hierarchy = []

    for org in organizations:
        # Fetch active branches for this org
        branches = Branch.objects.filter(organization=org, active=1).order_by('branch_name')
        if branch_id_filter:
            branches = branches.filter(branch_id=branch_id_filter)
        branch_list = []

        for branch in branches:
            # Fetch Staff
            staff_members = Staff.objects.filter(branch=branch, active=1).order_by('name')

            # Base Log Query
            logs_qs = VehicleLog.objects.filter(branch=branch)
            guests_qs = GuestVehicle.objects.filter(branch=branch)

            # Apply Filters for Logs
            if parsed_start_date:
                if parsed_end_date:
                    start_dt = datetime.combine(parsed_start_date, datetime.min.time())
                    end_dt = datetime.combine(parsed_end_date, datetime.max.time())
                    if settings.USE_TZ:
                        start_dt = timezone.make_aware(start_dt)
                        end_dt = timezone.make_aware(end_dt)
                    logs_qs = logs_qs.filter(timestamp__range=(start_dt, end_dt))
                else:
                    start_dt = datetime.combine(parsed_start_date, datetime.min.time())
                    end_dt = datetime.combine(parsed_start_date, datetime.max.time())
                    if settings.USE_TZ:
                        start_dt = timezone.make_aware(start_dt)
                        end_dt = timezone.make_aware(end_dt)
                    logs_qs = logs_qs.filter(timestamp__range=(start_dt, end_dt))

            if scan_type_filter in ['entry', 'exit']:
                logs_qs = logs_qs.filter(scan_type=scan_type_filter)

            # Apply Filters for Guests (separate from logs)
            if parsed_guest_start_date and parsed_guest_end_date:
                g_start_dt = datetime.combine(parsed_guest_start_date, datetime.min.time())
                g_end_dt = datetime.combine(parsed_guest_end_date, datetime.max.time())
                if settings.USE_TZ:
                    g_start_dt = timezone.make_aware(g_start_dt)
                    g_end_dt = timezone.make_aware(g_end_dt)
                guests_qs = guests_qs.filter(
                    Q(entry_time__range=(g_start_dt, g_end_dt)) |
                    Q(exit_time__range=(g_start_dt, g_end_dt))
                )
            elif parsed_guest_start_date:
                g_start_dt = datetime.combine(parsed_guest_start_date, datetime.min.time())
                g_end_dt = datetime.combine(parsed_guest_start_date, datetime.max.time())
                if settings.USE_TZ:
                    g_start_dt = timezone.make_aware(g_start_dt)
                    g_end_dt = timezone.make_aware(g_end_dt)
                guests_qs = guests_qs.filter(
                    Q(entry_time__range=(g_start_dt, g_end_dt)) |
                    Q(exit_time__range=(g_start_dt, g_end_dt))
                )

            # Apply Scan Type Filter to Guests
            if scan_type_filter == 'exit':
                guests_qs = guests_qs.filter(exit_time__isnull=False)

            # Apply Status Filter for Guests
            if guest_status == 'inside':
                guests_qs = guests_qs.filter(exit_time__isnull=True)
            elif guest_status == 'exited':
                guests_qs = guests_qs.filter(exit_time__isnull=False)

            # Separate Entry and Exit
            # Exclude guest logs from main entry/exit logs to prevent duplication
            entry_logs = logs_qs.filter(scan_type='entry').exclude(vehicle_type='guest').order_by('-timestamp')
            exit_logs = logs_qs.filter(scan_type='exit').exclude(vehicle_type='guest').order_by('-timestamp')

            # Guest Logs
            guest_entry_logs = logs_qs.filter(scan_type='entry', vehicle_type='guest').order_by('-timestamp')
            guest_exit_logs = logs_qs.filter(scan_type='exit', vehicle_type='guest').order_by('-timestamp')

            # Branch Stats
            v_count = Vehicle.objects.filter(branch=branch, active=1).count()

            branch_list.append({
                'obj': branch,
                'staff': staff_members,
                'entry_logs': entry_logs,
                'exit_logs': exit_logs,
                'guest_entry_logs': guest_entry_logs,
                'guest_exit_logs': guest_exit_logs,
                'vehicle_count': v_count,
                'guest_count': guests_qs.count(),
                'guest_vehicles': guests_qs.order_by('-entry_time'),
                'staff_count': staff_members.count(),
                'log_count': logs_qs.count()
            })

        org_hierarchy.append({
            'obj': org,
            'branches': branch_list,
            'branch_count': branches.count()
        })

    states = Organization.objects.filter(active=1).values_list('state', flat=True).distinct()

    return render(request, "super_admin_dashboard.html", {
        "admin_name": "gokulapriya",
        "admin_type": "super",
        "total_orgs": total_orgs,
        "total_branches": total_branches,
        "total_staff": total_staff,
        "total_vehicles": total_vehicles,
        "total_entries_today": total_entries_today,
        "total_exits_today": total_exits_today,
        "total_guest_entries_today": total_guest_entries_today,
        "total_guest_exits_today": total_guest_exits_today,
        "org_hierarchy": org_hierarchy,
        "start_date": start_date,
        "end_date": end_date,
        "scan_type_filter": scan_type_filter,
        "guest_start_date": guest_start_date,
        "guest_end_date": guest_end_date,
        "guest_status": guest_status,
        "open_logs": open_logs,
        "open_guests": open_guests,
        "open_collapse": open_collapse,
        "branch_id_filter": branch_id_filter,
    })

def org_admin_dashboard(request):
    # ✅ Get org_id from session
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Organization ID not found. Please login again.")
        return redirect("admin_login")

    # Filter Parameters
    start_date = request.GET.get('start_date', '').strip()
    end_date = request.GET.get('end_date', '').strip()
    scan_type_filter = request.GET.get('scan_type', 'both')

    # Parse dates if provided
    parsed_start_date = None
    parsed_end_date = None
    if start_date:
        try:
            parsed_start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_start_date = None
    if end_date:
        try:
            parsed_end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_end_date = None

    # Ensure end_date is not before start_date
    if parsed_start_date and parsed_end_date and parsed_end_date < parsed_start_date:
        parsed_end_date = parsed_start_date

    # Guest Filter Parameters
    guest_start_date = request.GET.get('guest_start_date', '').strip()
    guest_end_date = request.GET.get('guest_end_date', '').strip()

    # Parse guest dates if provided
    parsed_guest_start_date = None
    parsed_guest_end_date = None
    if guest_start_date:
        try:
            parsed_guest_start_date = datetime.strptime(guest_start_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_guest_start_date = None
    if guest_end_date:
        try:
            parsed_guest_end_date = datetime.strptime(guest_end_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_guest_end_date = None

    # Ensure guest end_date is not before start_date
    if parsed_guest_start_date and parsed_guest_end_date and parsed_guest_end_date < parsed_guest_start_date:
        parsed_guest_end_date = parsed_guest_start_date

    # Fallback: Use main date filter for guests if guest filter is not set
    if not parsed_guest_start_date and parsed_start_date:
        parsed_guest_start_date = parsed_start_date
    if not parsed_guest_end_date and parsed_end_date:
        parsed_guest_end_date = parsed_end_date

    # 1. Fetch Organization Statistics
    org_branches_qs = Branch.objects.filter(organization__org_id=org_id, active=1)
    total_branches = org_branches_qs.count()
    total_staff = Staff.objects.filter(branch__organization__org_id=org_id, active=1).count()
    total_vehicles = Vehicle.objects.filter(branch__organization__org_id=org_id, active=1).count()

    today = timezone.now().date()
    today = timezone.localdate()
    total_entries_today = VehicleLog.objects.filter(branch__organization__org_id=org_id, scan_type='entry', timestamp__date=today).count()
    total_exits_today = VehicleLog.objects.filter(branch__organization__org_id=org_id, scan_type='exit', timestamp__date=today).count()
    total_guest_entries_today = VehicleLog.objects.filter(branch__organization__org_id=org_id, scan_type='entry', vehicle_type='guest', timestamp__date=today).count()
    total_guest_exits_today = VehicleLog.objects.filter(branch__organization__org_id=org_id, scan_type='exit', vehicle_type='guest', timestamp__date=today).count()

    # 2. Hierarchical Data Construction (Branches -> Staff/Logs)
    branches = org_branches_qs.order_by('branch_name')

    branch_hierarchy = []
    for branch in branches:
        # Fetch Staff
        staff_members = Staff.objects.filter(branch=branch, active=1).order_by('name')

        # Base Log Query
        logs_qs = VehicleLog.objects.filter(branch=branch)
        guests_qs = GuestVehicle.objects.filter(branch=branch)

        # Apply Filters for Logs
        if parsed_start_date and parsed_end_date:
            start_dt = datetime.combine(parsed_start_date, datetime.min.time())
            end_dt = datetime.combine(parsed_end_date, datetime.max.time())
            if settings.USE_TZ:
                start_dt = timezone.make_aware(start_dt)
                end_dt = timezone.make_aware(end_dt)
            logs_qs = logs_qs.filter(timestamp__range=(start_dt, end_dt))
        elif parsed_start_date:
            start_dt = datetime.combine(parsed_start_date, datetime.min.time())
            end_dt = datetime.combine(parsed_start_date, datetime.max.time())
            if settings.USE_TZ:
                start_dt = timezone.make_aware(start_dt)
                end_dt = timezone.make_aware(end_dt)
            logs_qs = logs_qs.filter(timestamp__range=(start_dt, end_dt))

        if scan_type_filter in ['entry', 'exit']:
            logs_qs = logs_qs.filter(scan_type=scan_type_filter)

        # Apply Filters for Guests (separate from logs)
        if parsed_guest_start_date and parsed_guest_end_date:
            g_start_dt = datetime.combine(parsed_guest_start_date, datetime.min.time())
            g_end_dt = datetime.combine(parsed_guest_end_date, datetime.max.time())
            if settings.USE_TZ:
                g_start_dt = timezone.make_aware(g_start_dt)
                g_end_dt = timezone.make_aware(g_end_dt)
            guests_qs = guests_qs.filter(
                Q(entry_time__range=(g_start_dt, g_end_dt)) |
                Q(exit_time__range=(g_start_dt, g_end_dt))
            )
        elif parsed_guest_start_date:
            g_start_dt = datetime.combine(parsed_guest_start_date, datetime.min.time())
            g_end_dt = datetime.combine(parsed_guest_start_date, datetime.max.time())
            if settings.USE_TZ:
                g_start_dt = timezone.make_aware(g_start_dt)
                g_end_dt = timezone.make_aware(g_end_dt)
            guests_qs = guests_qs.filter(
                Q(entry_time__range=(g_start_dt, g_end_dt)) |
                Q(exit_time__range=(g_start_dt, g_end_dt))
            )

        # Separate Entry and Exit
        # Exclude guest logs from main entry/exit logs to prevent duplication
        entry_logs = logs_qs.filter(scan_type='entry').exclude(vehicle_type='guest').order_by('-timestamp')
        exit_logs = logs_qs.filter(scan_type='exit').exclude(vehicle_type='guest').order_by('-timestamp')

        # Guest Logs
        guest_entry_logs = logs_qs.filter(scan_type='entry', vehicle_type='guest').order_by('-timestamp')
        guest_exit_logs = logs_qs.filter(scan_type='exit', vehicle_type='guest').order_by('-timestamp')

        branch_hierarchy.append({
            'obj': branch,
            'staff': staff_members,
            'entry_logs': entry_logs,
            'exit_logs': exit_logs,
            'guest_entry_logs': guest_entry_logs,
            'guest_exit_logs': guest_exit_logs,
            'guest_vehicles': guests_qs.order_by('-entry_time'),
            'guest_count': guests_qs.count(),
            'vehicle_count': Vehicle.objects.filter(branch=branch, active=1).count(),
            'staff_count': staff_members.count(),
            'log_count': logs_qs.count(),
        })

    admin_name = request.session.get('admin_name', 'Organization Admin')
    return render(request, "org_admin_dashboard.html", {
        "admin_type": "org",
        "org_id": org_id,
        "admin_name": admin_name,
        "total_branches": total_branches,
        "total_staff": total_staff,
        "total_vehicles": total_vehicles,
        "total_entries_today": total_entries_today,
        "total_exits_today": total_exits_today,
        "total_guest_entries_today": total_guest_entries_today,
        "total_guest_exits_today": total_guest_exits_today,
        "branch_hierarchy": branch_hierarchy,
        "start_date": start_date,
        "end_date": end_date,
        "scan_type_filter": scan_type_filter,
        "guest_start_date": guest_start_date,
        "guest_end_date": guest_end_date,
    })


def branch_admin_dashboard(request):
    # ✅ Get org_id and branch_id from session
    org_id = request.session.get("org_id")
    branch_id = request.session.get("branch_id")

    if not org_id or not branch_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")

    # --- Date Filtering ---
    start_date = request.GET.get('start_date', '').strip()
    end_date = request.GET.get('end_date', '').strip()
    scan_type_filter = request.GET.get('scan_type', 'both')

    # Parse dates if provided
    parsed_start_date = None
    parsed_end_date = None
    if start_date:
        try:
            parsed_start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_start_date = None
    if end_date:
        try:
            parsed_end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_end_date = None

    # --- Guest Vehicle Filtering ---
    guest_start_date = request.GET.get('guest_start_date', '').strip()
    guest_end_date = request.GET.get('guest_end_date', '').strip()


    # Parse guest dates if provided
    parsed_guest_start_date = None
    parsed_guest_end_date = None
    if guest_start_date:
        try:
            parsed_guest_start_date = datetime.strptime(guest_start_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_guest_start_date = None
    if guest_end_date:
        try:
            parsed_guest_end_date = datetime.strptime(guest_end_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_guest_end_date = None

    # Fetch Branch
    branch = Branch.objects.filter(branch_id=branch_id, organization__org_id=org_id).first()
    if not branch:
        messages.error(request, "Branch not found.")
        return redirect("admin_login")

    # --- Statistics ---
    total_security_staff = Staff.objects.filter(branch=branch, role='security', active=1).count()
    total_vehicles = Vehicle.objects.filter(branch=branch, active=1).count()

    # Base Query
    logs_qs = VehicleLog.objects.filter(branch=branch)
    guests_qs = GuestVehicle.objects.filter(branch=branch)

    # Apply Date Filters for Logs
    if parsed_start_date and parsed_end_date:
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_end_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs_qs = logs_qs.filter(timestamp__range=(start_dt, end_dt))
    elif parsed_start_date:
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_start_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs_qs = logs_qs.filter(timestamp__range=(start_dt, end_dt))

    # Apply Guest Vehicle Filters (independent of log filters)
    if parsed_guest_start_date and parsed_guest_end_date:
        g_start_dt = datetime.combine(parsed_guest_start_date, datetime.min.time())
        g_end_dt = datetime.combine(parsed_guest_end_date, datetime.max.time())
        if settings.USE_TZ:
            g_start_dt = timezone.make_aware(g_start_dt)
            g_end_dt = timezone.make_aware(g_end_dt)
        guests_qs = guests_qs.filter(
            Q(entry_time__range=(g_start_dt, g_end_dt)) |
            Q(exit_time__range=(g_start_dt, g_end_dt))
        )
    elif parsed_guest_start_date:
        g_start_dt = datetime.combine(parsed_guest_start_date, datetime.min.time())
        g_end_dt = datetime.combine(parsed_guest_start_date, datetime.max.time())
        if settings.USE_TZ:
            g_start_dt = timezone.make_aware(g_start_dt)
            g_end_dt = timezone.make_aware(g_end_dt)
        guests_qs = guests_qs.filter(
            Q(entry_time__range=(g_start_dt, g_end_dt)) |
            Q(exit_time__range=(g_start_dt, g_end_dt))
        )

    # Apply Scan Type Filter to Guests
    if scan_type_filter == 'exit':
        guests_qs = guests_qs.filter(exit_time__isnull=False)

    # Counts for the selected date/range
    total_guests = guests_qs.count()
    total_entries = logs_qs.filter(scan_type='entry').count()
    total_exits = logs_qs.filter(scan_type='exit').count()

    # Calculate Today's Counts specifically for the dashboard cards
    today = timezone.localdate()
    total_entries_today = VehicleLog.objects.filter(branch=branch, scan_type='entry', timestamp__date=today).count()
    total_exits_today = VehicleLog.objects.filter(branch=branch, scan_type='exit', timestamp__date=today).count()

    # Apply Scan Type Filter
    if scan_type_filter in ['entry', 'exit']:
        logs_qs = logs_qs.filter(scan_type=scan_type_filter)

    # Separate Entry and Exit logs
    entry_logs = logs_qs.filter(scan_type='entry').order_by('-timestamp')
    exit_logs = logs_qs.filter(scan_type='exit').order_by('-timestamp')

    # Calculate duration for exit logs
    for log in exit_logs:
        # Find the latest entry for this vehicle before this exit
        entry_log = VehicleLog.objects.filter(
            vehicle_number=log.vehicle_number,
            scan_type='entry',
            timestamp__lt=log.timestamp,
            branch=log.branch
        ).order_by('-timestamp').first()
        if entry_log:
            duration_seconds = (log.timestamp - entry_log.timestamp).total_seconds()
            duration_hours = duration_seconds / 3600
            # Check if late exit for commercial vehicles
            vehicle = Vehicle.objects.filter(vehicle_info__vehicle_number_plate=log.vehicle_number, purpose='Commercial', branch=log.branch).first()
            if vehicle and vehicle.exit_time:
                entry_date = entry_log.timestamp.date()
                if vehicle.entry_time <= vehicle.exit_time:
                    # Same day allowed exit
                    allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date, vehicle.exit_time))
                else:
                    # Next day allowed exit
                    allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date + timedelta(days=1), vehicle.exit_time))
                if log.timestamp > allowed_exit_dt:
                    log.is_late_exit = True  # Mark as late exit
                    log.notes = "Late Exit"
                else:
                    log.is_late_exit = False
                    log.notes = "On Time"
            else:
                log.is_late_exit = False
                log.notes = "On Time"
            log.duration_hours = round(duration_hours, 2)
        else:
            log.duration_hours = None
            log.notes = "No Entry Found"

    # For entry logs, calculate duration: if corresponding exit exists, to exit, else to now
    for log in entry_logs:
        exit_log = VehicleLog.objects.filter(
            vehicle_number=log.vehicle_number,
            scan_type='exit',
            timestamp__gt=log.timestamp,
            branch=log.branch
        ).order_by('timestamp').first()
        if exit_log:
            duration_seconds = (exit_log.timestamp - log.timestamp).total_seconds()
            duration_hours = duration_seconds / 3600
            log.duration_hours = round(duration_hours, 2)
            # Check if the exit was late
            vehicle = Vehicle.objects.filter(vehicle_info__vehicle_number_plate=log.vehicle_number, purpose='Commercial', branch=log.branch).first()
            if vehicle and vehicle.exit_time:
                entry_date = log.timestamp.date()
                if vehicle.entry_time <= vehicle.exit_time:
                    allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date, vehicle.exit_time))
                else:
                    allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date + timedelta(days=1), vehicle.exit_time))
                if exit_log.timestamp > allowed_exit_dt:
                    log.notes = "Duration to exit - Late Exit"
                else:
                    log.notes = "Duration to exit - On Time"
            else:
                log.notes = "Duration to exit"
        else:
            duration_seconds = (timezone.now() - log.timestamp).total_seconds()
            duration_hours = duration_seconds / 3600
            log.duration_hours = round(duration_hours, 2)
            log.notes = "Duration to now"

    admin_name = request.session.get('admin_name', 'Branch Admin')
    return render(request, "branch_admin_dashboard.html", {
        "admin_type": "branch",
        "org_id": org_id,
        "branch_id": branch_id,
        "start_date": start_date,
        "end_date": end_date,
        "scan_type_filter": scan_type_filter,
        "guest_start_date": guest_start_date,
        "guest_end_date": guest_end_date,
        "total_security_staff": total_security_staff,
        "total_vehicles": total_vehicles,
        "total_guests": total_guests,
        "total_entries": total_entries,
        "total_exits": total_exits,
        "total_entries_today": total_entries_today,
        "total_exits_today": total_exits_today,
        "entry_logs": entry_logs,
        "exit_logs": exit_logs,
        "guest_vehicles": guests_qs.order_by('-entry_time'),
        "admin_name": admin_name,
    })


def transport_dashboard(request):
    if request.session.get("admin_type") != "transport":
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")

    staff_id = request.session.get("staff_id")
    admin_type = request.session.get("admin_type")

    # Get branch admin name who created this transport staff
    staff = Staff.objects.filter(id=staff_id).first()
    branch_admin_name = staff.branch.branch_admin_name if staff and staff.branch else "Unknown"

    # Statistics - RBAC: Transport staff see only their own records
    if admin_type == "transport":
        total_vehicles = Vehicle.objects.filter(branch__branch_id=branch_id, branch__organization__org_id=org_id, registered_by_id=staff_id, active=1).count()
        total_owners = VehicleOwner.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, created_by_id=staff_id, active=1).count()
        total_drivers = Driver.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, created_by_id=staff_id, active=1).count()
    else:
        total_vehicles = Vehicle.objects.filter(branch__branch_id=branch_id, branch__organization__org_id=org_id, active=1).count()
        total_owners = VehicleOwner.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, active=1).count()
        total_drivers = Driver.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, active=1).count()

    total_guests = GuestVehicle.objects.filter(branch__branch_id=branch_id, branch__organization__org_id=org_id).count()

    today = timezone.now().date()
    today = timezone.localdate()
    total_entries_today = VehicleLog.objects.filter(
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id,
        scan_type='entry',
        timestamp__date=today
    ).count()

    total_exits_today = VehicleLog.objects.filter(
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id,
        scan_type='exit',
        timestamp__date=today
    ).count()

    # Reports: logs with notes/audio and no vehicle_type (implies unregistered/reported)
    total_reports = VehicleLog.objects.filter(
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id
    ).filter(
        Q(notes__isnull=False) & ~Q(notes='') | Q(audio_note__isnull=False)
    ).count()

    # Lists for sidebar
    drivers = Driver.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, active=1)
    drivers_list = []
    for driver in drivers:
        assigned_vehicle = driver.vehicle_set.filter(active=1).first()  # Assuming one vehicle per driver
        if assigned_vehicle and assigned_vehicle.vehicle_info:
            vehicle_plate = assigned_vehicle.vehicle_info.vehicle_number_plate
            status = 'active'
        else:
            vehicle_plate = "Not Assigned"
            status = 'inactive'
        drivers_list.append({
            'name': driver.driver_name,
            'mobile_number': driver.mobile_number,
            'vehicle': vehicle_plate,
            'status': status
        })

    owners_list = VehicleOwner.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, active=1).values_list('owner_name', flat=True)

    vehicles_list = VehicleInfo.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, active=1).values_list('vehicle_number_plate', flat=True)

    notifications = Notification.objects.filter(recipient_id=staff_id, is_read=False).order_by('-created_at')
    notification_count = notifications.count()

    return render(request, "transport_dashboard.html", {
        "admin_name": request.session.get('admin_name', 'Transport Admin'),
        "admin_type": "transport",
        "branch_id": branch_id,
        "branch_admin_name": branch_admin_name,
        "total_vehicles": total_vehicles,
        "total_owners": total_owners,
        "total_drivers": total_drivers,
        "total_guests": total_guests,
        "total_entries_today": total_entries_today,
        "total_exits_today": total_exits_today,
        "total_reports": total_reports,
        "drivers_list": drivers_list,
        "owners_list": owners_list,
        "vehicles_list": vehicles_list,
        "notifications": notifications,
        "notification_count": notification_count,
    })

def transport_drivers(request):
    admin_type = request.session.get("admin_type")
    if admin_type not in ["transport", "branch"]:
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")
    staff_id = request.session.get("staff_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")

    transport_id = request.GET.get('transport_id')
    mode = request.GET.get('mode', '')
    if transport_id and admin_type == 'branch':
        # Filter by specific transport staff
        drivers_qs = Driver.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, active=1, created_by_id=transport_id).select_related('branch', 'organization', 'created_by')
    else:
        drivers_qs = Driver.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, active=1).select_related('branch', 'organization', 'created_by')
        if admin_type == 'transport':
            drivers_qs = drivers_qs.filter(created_by_id=staff_id)
        # For branch admin without transport_id, show all drivers in the branch

    # Apply filters
    search_query = request.GET.get('search', '')
    if search_query:
        drivers_qs = drivers_qs.filter(
            Q(driver_name__icontains=search_query) |
            Q(mobile_number__icontains=search_query) |
            Q(email__icontains=search_query)
        )

    # Prepare display data for template
    drivers = list(drivers_qs)
    for driver in drivers:
        if driver.created_by_type == 3:  # Created by Branch Admin
            if driver.created_by:  # Created FOR a transport staff
                driver.created_by_display = f"{driver.created_by.name} (by {driver.created_by_branch})"
            else:  # Created for the branch itself
                driver.created_by_display = f"{driver.created_by_branch} (Branch Admin)"
        elif driver.created_by:
            driver.created_by_display = driver.created_by.name
        else:
            driver.created_by_display = "Unknown"

    return render(request, "transport_drivers.html", {
        "admin_name": request.session.get('admin_name', 'Transport Admin'),
        "admin_type": admin_type,
        "drivers": drivers,
        "search_query": search_query,
        "mode": mode,
    })

def transport_owners(request):
    admin_type = request.session.get("admin_type")
    if admin_type not in ["transport", "branch"]:
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")
    staff_id = request.session.get("staff_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")
    transport_id = request.GET.get('transport_id')
    owners_qs = VehicleOwner.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, active=1).select_related('branch', 'organization', 'created_by')
    if admin_type == 'transport':
        owners_qs = owners_qs.filter(created_by_id=staff_id)
    elif transport_id and admin_type == 'branch':
        owners_qs = owners_qs.filter(created_by_id=transport_id)
    # For branch admin without transport_id, show all owners in the branch

    # Apply filters
    search_query = request.GET.get('search', '')
    if search_query:
        owners_qs = owners_qs.filter(
            Q(owner_name__icontains=search_query) |
            Q(mobile_number__icontains=search_query) |
            Q(email__icontains=search_query)
        )

    # Prepare display data for template
    owners = list(owners_qs)
    for owner in owners:
        if owner.created_by_type == 3:  # Created by Branch Admin
            if owner.created_by:  # Created FOR a transport staff
                owner.created_by_display = f"{owner.created_by.name} (by {owner.created_by_branch})"
            else:  # Created for the branch itself
                owner.created_by_display = f"{owner.created_by_branch} (Branch Admin)"
        elif owner.created_by:
            owner.created_by_display = owner.created_by.name
        else:
            owner.created_by_display = "Unknown"

    return render(request, "transport_owners.html", {
        "admin_name": request.session.get('admin_name', 'Transport Admin'),
        "admin_type": admin_type,
        "owners": owners,
        "search_query": search_query,
    })

def transport_vehicles(request):
    admin_type = request.session.get("admin_type")
    if admin_type not in ["transport", "branch"]:
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")

    staff_id = request.session.get("staff_id")
    transport_id = request.GET.get('transport_id')
    vehicles_qs = VehicleInfo.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, active=1).select_related('branch', 'organization', 'created_by')
    if admin_type == 'transport':
        vehicles_qs = vehicles_qs.filter(created_by_id=staff_id)
    elif transport_id and admin_type == 'branch':
        vehicles_qs = vehicles_qs.filter(created_by_id=transport_id)
    # For branch admin without transport_id, show all vehicle infos in the branch

    # Apply filters
    search_query = request.GET.get('search', '')
    if search_query:
        vehicles_qs = vehicles_qs.filter(
            Q(vehicle_number_plate__icontains=search_query) |
            Q(vehicle_model__icontains=search_query) |
            Q(vehicle_type__icontains=search_query)
        )

    # Prepare display data for template
    vehicles = list(vehicles_qs)
    for vehicle in vehicles:
        if vehicle.created_by_type == 3:  # Created by Branch Admin
            if vehicle.created_by:  # Created FOR a transport staff
                vehicle.created_by_display = f"{vehicle.created_by.name} (by {vehicle.created_by_branch})"
            else:  # Created for the branch itself
                vehicle.created_by_display = f"{vehicle.created_by_branch} (Branch Admin)"
        elif vehicle.created_by:
            vehicle.created_by_display = vehicle.created_by.name
        else:
            vehicle.created_by_display = "Unknown"

    return render(request, "transport_vehicles.html", {
        "admin_name": request.session.get('admin_name', 'Transport Admin'),
        "admin_type": admin_type,
        "vehicles": vehicles,
        "search_query": search_query,
    })

# Edit and Delete for Drivers
def edit_driver(request, driver_id):
    admin_type = request.session.get("admin_type")
    if admin_type not in ["transport", "branch"]:
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    staff_id = request.session.get("staff_id")

    if admin_type == 'transport':
        driver = get_object_or_404(Driver, id=driver_id, created_by_id=staff_id, active=1)
    else:  # branch admin
        driver = get_object_or_404(Driver, id=driver_id, branch__branch_id=branch_id, active=1)

    if request.method == "POST":
        driver_name = request.POST.get("driver_name", "").strip()
        mobile_number = request.POST.get("mobile_number", "").strip()
        email = request.POST.get("email", "").strip()

        # -------- VALIDATIONS --------
        if not driver_name:
            messages.error(request, "Driver name is required")
        elif not re.fullmatch(r"\d{10}", mobile_number):
            messages.error(request, "Mobile number must be exactly 10 digits")
        elif not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", email):
            messages.error(request, "Enter a valid email address")
        else:
            driver.driver_name = driver_name
            driver.mobile_number = mobile_number
            driver.email = email
            if "license_image" in request.FILES:
                driver.license_image = request.FILES["license_image"]
            if "driver_image" in request.FILES:
                driver.driver_image = request.FILES["driver_image"]

            if admin_type == 'branch':
                driver.modified_by_type = 3
                driver.modifier_id = branch_id
                if driver.created_by:
                    admin_name = request.session.get('admin_name', 'A branch admin')
                    message = f"The record for driver '{driver.driver_name}' was updated by {admin_name}."
                    Notification.objects.create(
                        recipient=driver.created_by,
                        message=message,
                        link=reverse('edit_driver', args=[driver.id])
                    )
            else:
                driver.modified_by_type = 4
                driver.modifier_id = staff_id

            driver.save()
            messages.success(request, "Driver updated successfully")
            if admin_type == 'branch' and driver.created_by and driver.created_by.role == 'transport':
                return redirect(reverse('transport_drivers') + f'?transport_id={driver.created_by.id}')
            else:
                return redirect("transport_drivers")

    return render(request, "edit_driver.html", {"driver": driver, "admin_type": admin_type})

def delete_driver(request, driver_id):
    admin_type = request.session.get("admin_type")
    if admin_type not in ["transport", "branch"]:
        return redirect("admin_login")

    # Determine redirect URL before deletion
    driver = get_object_or_404(Driver, id=driver_id)
    if admin_type == 'branch' and driver.created_by and driver.created_by.role == 'transport':
        redirect_url = reverse('transport_drivers') + f'?transport_id={driver.created_by.id}'
    else:
        redirect_url = reverse('transport_drivers')

    if admin_type == 'transport':
        messages.error(request, "Transport staff cannot delete drivers.")
        return HttpResponseRedirect(referer_url)

    branch_id = request.session.get("branch_id")
    driver = get_object_or_404(Driver, id=driver_id, branch__branch_id=branch_id)

    # Check if driver is referenced in any active Vehicle
    if Vehicle.objects.filter(driver=driver, active=1).exists():
        messages.error(request, "Cannot delete driver, as they are assigned to registered vehicles.")
        return redirect(redirect_url)

    if driver.created_by and driver.active == 1:
        admin_name = request.session.get('admin_name', 'A branch admin')
        message = f"The record for driver '{driver.driver_name}' was deleted by {admin_name}."
        Notification.objects.create(recipient=driver.created_by, message=message)

    driver.active = 0
    driver.modified_by_type = 3
    driver.modifier_id = branch_id
    driver.save()
    messages.success(request, "Driver deleted successfully")
    return redirect(redirect_url)

# Edit and Delete for Owners
def edit_owner(request, owner_id):
    admin_type = request.session.get("admin_type")
    if admin_type not in ["transport", "branch"]:
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    staff_id = request.session.get("staff_id")

    if admin_type == 'transport':
        owner = get_object_or_404(VehicleOwner, id=owner_id, created_by_id=staff_id, active=1)
    else:  # branch admin
        owner = get_object_or_404(VehicleOwner, id=owner_id, branch__branch_id=branch_id, active=1)

    if request.method == "POST":
        owner_name = request.POST.get("owner_name", "").strip()
        mobile_number = request.POST.get("mobile_number", "").strip()
        address = request.POST.get("address", "").strip()
        email = request.POST.get("email", "").strip()

        # -------- VALIDATIONS --------
        if not owner_name:
            messages.error(request, "Owner name is required")
        elif not re.fullmatch(r"\d{10}", mobile_number):
            messages.error(request, "Mobile number must be exactly 10 digits")
        elif not address:
            messages.error(request, "Address is required")
        elif not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", email):
            messages.error(request, "Enter a valid email address")
        else:
            owner.owner_name = owner_name
            owner.mobile_number = mobile_number
            owner.address = address
            owner.email = email
            if "owner_image" in request.FILES:
                owner.owner_image = request.FILES["owner_image"]

            if admin_type == 'branch':
                owner.modified_by_type = 3
                owner.modified_by_id = branch_id
                owner.modifier_id = branch_id
                if owner.created_by:
                    admin_name = request.session.get('admin_name', 'A branch admin')
                    message = f"The record for owner '{owner.owner_name}' was updated by {admin_name}."
                    Notification.objects.create(
                        recipient=owner.created_by,
                        message=message,
                        link=reverse('edit_owner', args=[owner.id])
                    )
            else:
                owner.modified_by_type = 4
                owner.modified_by_id = staff_id

            owner.save()
            messages.success(request, "Owner updated successfully")
            if admin_type == 'branch' and owner.created_by and owner.created_by.role == 'transport':
                return redirect(reverse('transport_owners') + f'?transport_id={owner.created_by.id}')
            else:
                return redirect("transport_owners")

    return render(request, "edit_owner.html", {"owner": owner, "admin_type": admin_type})

def delete_owner(request, owner_id):
    admin_type = request.session.get("admin_type")
    if admin_type not in ["transport", "branch"]:
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    
    # Determine redirect URL before deletion
    owner = get_object_or_404(VehicleOwner, id=owner_id)
    if admin_type == 'branch' and owner.created_by and owner.created_by.role == 'transport':
        redirect_url = reverse('transport_owners') + f'?transport_id={owner.created_by.id}'
    else:
        redirect_url = reverse('transport_owners')

    if admin_type == 'transport':
        messages.error(request, "Transport staff cannot delete owners.")
        return redirect(redirect_url)

    owner = get_object_or_404(VehicleOwner, id=owner_id, branch__branch_id=branch_id)

    # Check if owner is referenced in any active Vehicle
    if Vehicle.objects.filter(owner=owner, active=1).exists():
        messages.error(request, "Cannot delete owner, as they are assigned to registered vehicles.")
        return redirect(redirect_url)
    
    if owner.created_by and owner.active == 1:
        admin_name = request.session.get('admin_name', 'A branch admin')
        message = f"The record for owner '{owner.owner_name}' was deleted by {admin_name}."
        Notification.objects.create(recipient=owner.created_by, message=message)

    owner.active = 0
    owner.modified_by_type = 3
    owner.modifier_id = branch_id
    owner.save()
    messages.success(request, "Owner deleted successfully")
    return redirect(redirect_url)
# Edit and Delete for Vehicles
def edit_vehicle_info(request, vehicle_id):
    admin_type = request.session.get("admin_type")
    if admin_type not in ["transport", "branch"]:
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    staff_id = request.session.get("staff_id")

    if admin_type == 'transport':
        vehicle = get_object_or_404(VehicleInfo, id=vehicle_id, created_by_id=staff_id, active=1)
    else:  # branch admin
        vehicle = get_object_or_404(VehicleInfo, id=vehicle_id, branch__branch_id=branch_id, active=1)

    if request.method == "POST":
        vehicle_number_plate = request.POST.get("vehicle_number_plate", "").strip()
        vehicle_model = request.POST.get("vehicle_model", "").strip()
        vehicle_type = request.POST.get("vehicle_type", "").strip()

        # -------- VALIDATIONS --------
        if not vehicle_number_plate:
            messages.error(request, "Vehicle number plate is required")
        elif not vehicle_model:
            messages.error(request, "Vehicle model is required")
        elif not vehicle_type:
            messages.error(request, "Vehicle type is required")
        else:
            vehicle.vehicle_number_plate = vehicle_number_plate
            vehicle.vehicle_model = vehicle_model
            vehicle.vehicle_type = vehicle_type
            if "vehicle_image" in request.FILES:
                vehicle.vehicle_image = request.FILES["vehicle_image"]

            if admin_type == 'branch':
                vehicle.modified_by_type = 3
                vehicle.modified_by_id = branch_id
                vehicle.modifier_id = branch_id
                if vehicle.created_by:
                    admin_name = request.session.get('admin_name', 'A branch admin')
                    message = f"The vehicle info for '{vehicle.vehicle_number_plate}' was updated by {admin_name}."
                    Notification.objects.create(
                        recipient=vehicle.created_by,
                        message=message,
                        link=reverse('edit_vehicle_info', args=[vehicle.id])
                    )
            else:
                vehicle.modified_by_type = 4
                vehicle.modified_by_id = staff_id

            vehicle.save()
            messages.success(request, "Vehicle updated successfully")
            if admin_type == 'branch' and vehicle.created_by and vehicle.created_by.role == 'transport':
                return redirect(reverse('transport_vehicles') + f'?transport_id={vehicle.created_by.id}')
            else:
                return redirect("transport_vehicles")

    return render(request, "edit_vehicle_info.html", {"vehicle": vehicle, "admin_type": admin_type})

def delete_vehicle_info(request, vehicle_id):
    admin_type = request.session.get("admin_type")
    if admin_type not in ["transport", "branch"]:
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    staff_id = request.session.get("staff_id")

    # Determine redirect URL before deletion
    vehicle_check = get_object_or_404(VehicleInfo, id=vehicle_id)
    if admin_type == 'branch' and vehicle_check.created_by and vehicle_check.created_by.role == 'transport':
        redirect_url = reverse('transport_vehicles') + f'?transport_id={vehicle_check.created_by.id}'
    else:
        redirect_url = reverse('transport_vehicles')
    
    if admin_type == 'transport':
        vehicle = get_object_or_404(VehicleInfo, id=vehicle_id, created_by_id=staff_id)
    else:  # branch admin
        vehicle = get_object_or_404(VehicleInfo, id=vehicle_id, branch__branch_id=branch_id)

    # Check if vehicle_info is referenced in any active Vehicle
    if Vehicle.objects.filter(vehicle_info=vehicle, active=1).exists():
        messages.error(request, "Cannot delete vehicle info, as it is assigned to registered vehicles.")
        return redirect(redirect_url)
    
    if admin_type == 'branch' and vehicle.created_by and vehicle.active == 1:
        admin_name = request.session.get('admin_name', 'A branch admin')
        message = f"The vehicle info for '{vehicle.vehicle_number_plate}' was deleted by {admin_name}."
        Notification.objects.create(recipient=vehicle.created_by, message=message)

    vehicle.active = 0
    vehicle.modified_by_type = 3 if admin_type == 'branch' else 4
    vehicle.modifier_id = branch_id if admin_type == 'branch' else str(staff_id)
    vehicle.save()
    messages.success(request, "Vehicle deleted successfully")
    return redirect(redirect_url)


def security_dashboard(request):
    if request.session.get("admin_type") != "security":
        return redirect("admin_login")

    staff_id = request.session.get("staff_id")
    if not staff_id:
        messages.error(request, "Staff information not found in session.")
        return redirect("admin_login")

    try:
        staff = Staff.objects.filter(id=staff_id).first()
        if not staff or not staff.branch:
            raise Branch.DoesNotExist
        branch = staff.branch
        today = timezone.now().date()
        today = timezone.localdate()

        # Count vehicles currently inside
        vehicles_inside_registered = Vehicle.objects.filter(branch=branch, is_inside=True).count()
        vehicles_inside_guest = GuestVehicle.objects.filter(branch=branch, is_inside=True).count()
        vehicles_inside = vehicles_inside_registered + vehicles_inside_guest

        # Count total entries and exits for today
        total_entries = VehicleLog.objects.filter(
            branch=branch, timestamp__date=today, scan_type='entry'
        ).count()

        total_exits = VehicleLog.objects.filter(
            branch=branch, timestamp__date=today, scan_type='exit'
        ).count()

        # Get today's logs to process for the chart
        logs = VehicleLog.objects.filter(
            branch=branch,
            timestamp__date=today
        ).order_by('timestamp')

        # Data for a bar chart: count of entries/exits per hour
        # And list of plates for details-on-hover
        entry_data = {'counts': [0] * 24, 'plates': [[] for _ in range(24)]}
        exit_data = {'counts': [0] * 24, 'plates': [[] for _ in range(24)]}

        for log in logs:
            hour = log.timestamp.hour
            if log.scan_type == 'entry':
                entry_data['counts'][hour] += 1
                entry_data['plates'][hour].append(log.vehicle_number)
            elif log.scan_type == 'exit':
                exit_data['counts'][hour] += 1
                exit_data['plates'][hour].append(log.vehicle_number)

        # Calculate late entries and exits for today
        commercial_vehicles = Vehicle.objects.filter(branch=branch, purpose='Commercial').select_related('vehicle_info')
        veh_map = {v.vehicle_info.vehicle_number_plate: v for v in commercial_vehicles if v.vehicle_info}

        late_entries = []
        late_exits = []

        for log in logs:
            vehicle = veh_map.get(log.vehicle_number)
            if vehicle:
                # Add driver info
                if vehicle.driver:
                    log.driver_name = vehicle.driver.driver_name
                    log.driver_phone = vehicle.driver.mobile_number

            if log.scan_type == 'entry' and vehicle.entry_time:
                # For late entry: compare entry time with allowed entry time on the same day
                log_time = timezone.localtime(log.timestamp).time()
                if log_time >= vehicle.entry_time:
                    log.allowed_time = vehicle.entry_time
                    late_entries.append(log)

            elif log.scan_type == 'exit' and vehicle.exit_time:
                # For late exit: find the corresponding entry log and calculate allowed exit time based on entry date
                entry_log = VehicleLog.objects.filter(
                    vehicle_number=log.vehicle_number,
                    scan_type='entry',
                    timestamp__lt=log.timestamp,
                    branch=log.branch
                ).order_by('-timestamp').first()

                if entry_log:
                    entry_date = entry_log.timestamp.date()
                    entry_date = timezone.localtime(entry_log.timestamp).date()
                    if vehicle.entry_time <= vehicle.exit_time:
                        # Same day allowed exit
                        allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date, vehicle.exit_time))
                    else:
                        # Next day allowed exit
                        allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date + timedelta(days=1), vehicle.exit_time))

                    # Exact time check
                    if log.timestamp >= allowed_exit_dt:
                        log.allowed_time = vehicle.exit_time
                        late_exits.append(log)

        context = {
            "admin_type": "security",
            "entry_chart_data": entry_data,
            "exit_chart_data": exit_data,
            "vehicles_inside": vehicles_inside,
            "total_entries": total_entries,
            "total_exits": total_exits,
            "late_entries": late_entries,
            "late_exits": late_exits,
            "logs": logs,  # Pass logs for chart data
        }
    except Branch.DoesNotExist:
        messages.error(request, "Branch not found.")
        context = {
            "admin_type": "security",
            "entry_chart_data": {'counts': [0] * 24, 'plates': [[] for _ in range(24)]},
            "exit_chart_data": {'counts': [0] * 24, 'plates': [[] for _ in range(24)]},
            "late_entries": [],
            "late_exits": [],
        }
    return render(request, "security_dashboard.html", context)

# ------------------ INDIA STATES & DISTRICTS ------------------
INDIA_DATA = {
    "Tamil Nadu": ["Chennai","Coimbatore","Madurai","Salem","Erode"],
    "Kerala": ["Thiruvananthapuram","Kochi","Kozhikode","Thrissur"],
    "Karnataka": ["Bangalore","Mysore","Mangalore","Hubli"],
}

# ------------------ AUTO ORG ID ------------------
def generate_org_id():
    # Find the organization with the highest ID number
    # This assumes org_id format is "O" + number
    last = Organization.objects.order_by('-created_at').first()
    if last:
        try:
            last_num = int(last.org_id[1:])
            return f"O{last_num + 1}"
        except ValueError:
            pass
    return "O1"

# ------------------ AUTO BRANCH ID ------------------
def generate_branch_id(org_id):
    last_branch = Branch.objects.filter(organization__org_id=org_id).order_by('-created_at').first()
    last_id = 0
    if last_branch and last_branch.branch_id.startswith("B"):
        last_id = int(last_branch.branch_id[1:])

    return f"B{last_id + 1}"

# ------------------ CREATE ORGANIZATION ADMIN ------------------
def create_organization_admin(request):
    org_id = generate_org_id()

    selected_state = request.POST.get("state", "")
    districts = INDIA_DATA.get(selected_state, [])
    form_data = request.POST if request.method == "POST" else {}

    if request.method == "POST" and "submit_form" in request.POST:
        org_name = request.POST.get("org_name", "").strip()
        state = request.POST.get("state", "").strip()
        district = request.POST.get("district", "").strip()
        address_line1 = request.POST.get("address_line1", "").strip()
        address_line2 = request.POST.get("address_line2", "").strip()
        pincode = request.POST.get("pincode", "").strip()
        admin_name = request.POST.get("organisation_admin_name", "").strip()
        email = request.POST.get("email", "").strip()
        phone = request.POST.get("phone_number", "").strip()
        password = request.POST.get("password", "").strip()

        # -------- VALIDATIONS --------
        if not org_name:
            messages.error(request, "Organization name is required")
        elif not state:
            messages.error(request, "Please select a state")
        elif not district:
            messages.error(request, "Please select a district")
        elif not address_line1:
            messages.error(request, "Address Line 1 is required")
        elif not re.fullmatch(r"\d{6}", pincode):
            messages.error(request, "Pincode must be exactly 6 digits")
        elif not admin_name:
            messages.error(request, "Admin name is required")
        elif not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", email):
            messages.error(request, "Enter a valid email address")
        elif not re.fullmatch(r"\d{10}", phone):
            messages.error(request, "Mobile number must be exactly 10 digits")
        elif not re.fullmatch(
            r"^(?=.*[A-Za-z])(?=.*\d)(?=.*[@$!%*?&]).{8}$",
            password
        ):
            messages.error(
                request,
                "Password must be exactly 8 characters and include alphabets, numbers, and special characters"
            )
        else:
            Organization.objects.create(
                org_id=org_id,
                org_name=org_name,
                country="India",
                state=state,
                district=district,
                address_line1=address_line1,
                address_line2=address_line2,
                pincode=pincode,
                organisation_admin_name=admin_name,
                email=email,
                phone_number=phone,
                password=password,
                logo=request.FILES.get("org_logo"),
                admin_type=2,
                created_by_type=1,
                active=1,
                created_at=datetime.now()
            )

            messages.success(request, "Organization Admin created successfully ✅")
            return redirect("create_org_admin")

        return render(request, "create_organization_admin.html", {
            "org_id": org_id,
            "states": INDIA_DATA.keys(),
            "districts": districts,
            "selected_state": state,
            "form_data": request.POST,
            "admin_type": "super"
        })

    return render(request, "create_organization_admin.html", {
        "org_id": org_id,
        "states": INDIA_DATA.keys(),
        "districts": districts,
        "selected_state": selected_state,
        "form_data": form_data,
        "admin_type": "super"
    })

# ------------------ LIST ORGANIZATION ADMINS ------------------
def list_organization_admins(request):
    # Only show active organization admins (active=1)
    admins = Organization.objects.filter(active=1)
    return render(request, "list_organization_admins.html", {
        "admins": admins,
        "admin_type": "super"
    })

# ------------------ UPDATE ORGANIZATION ADMIN ------------------
def update_org_admin(request, pk):
    org = get_object_or_404(Organization, pk=pk)
    if not org:
        messages.error(request, "Organization not found")
        return redirect("list_org_admins")

    selected_state = request.POST.get("state", org.state)
    districts = INDIA_DATA.get(selected_state, [])

    if request.method == "POST":
        org_name = request.POST.get("org_name", "").strip()
        state = request.POST.get("state", "").strip()
        district = request.POST.get("district", "").strip()
        address_line1 = request.POST.get("address_line1", "").strip()
        address_line2 = request.POST.get("address_line2", "").strip()
        pincode = request.POST.get("pincode", "").strip()
        admin_name = request.POST.get("organisation_admin_name", "").strip()
        email = request.POST.get("email", "").strip()
        phone = request.POST.get("phone_number", "").strip()

        # -------- VALIDATIONS --------
        if not org_name:
            messages.error(request, "Organization name is required")
        elif not state:
            messages.error(request, "Please select a state")
        elif not district:
            messages.error(request, "Please select a district")
        elif not address_line1:
            messages.error(request, "Address Line 1 is required")
        elif not re.fullmatch(r"\d{6}", pincode):
            messages.error(request, "Pincode must be exactly 6 digits")
        elif not admin_name:
            messages.error(request, "Admin name is required")
        elif not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", email):
            messages.error(request, "Enter a valid email address")
        elif not re.fullmatch(r"\d{10}", phone):
            messages.error(request, "Mobile number must be exactly 10 digits")
        else:
            org.org_name = org_name
            org.state = state
            org.district = district
            org.address_line1 = address_line1
            org.address_line2 = address_line2
            org.pincode = pincode
            org.organisation_admin_name = admin_name
            org.email = email
            org.phone_number = phone

            # Password Update Logic
            new_password = request.POST.get("new_password", "").strip()
            confirm_password = request.POST.get("confirm_password", "").strip()

            if new_password:
                if new_password != confirm_password:
                    messages.error(request, "Passwords do not match")
                    return render(request, "update_organization_admin.html", {
                        "org_data": org, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "super"
                    })

                if not re.fullmatch(r"^(?=.*[A-Za-z])(?=.*\d)(?=.*[@$!%*?&]).{8}$", new_password):
                    messages.error(request, "Password must be 8 characters with letter, number & special character")
                    return render(request, "update_organization_admin.html", {
                        "org_data": org, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "super"
                    })
                org.password = new_password

            if "org_logo" in request.FILES:
                org.logo = request.FILES["org_logo"]

            org.modified_by_type = 1  # Super Admin
            org.save()

            messages.success(request, "Organization Admin updated successfully")
            return redirect("list_org_admins")

    # Pre-fill form data from DB
    return render(request, "update_organization_admin.html", {
        "org_data": org,
        "states": INDIA_DATA.keys(),
        "districts": districts,
        "selected_state": selected_state,
        "admin_type": "super"
    })

# ------------------ DELETE ORGANIZATION ADMIN ------------------
def delete_org_admin(request, pk):
    # Soft delete: Set active to 0 instead of actually deleting
    org = get_object_or_404(Organization, pk=pk)
    
    if org:
        org.active = 0
        org.modified_by_type = 1  # Super Admin
        org.save()
        messages.success(request, "Organization Admin deleted successfully")
    else:
        messages.error(request, "Organization Admin not found")
    
    return redirect("list_org_admins")

# ----------------- Create Branch Admin -----------------
def create_branch_admin(request):
    # Get org_id from session
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Organization ID missing. Please login again.")
        return redirect("admin_login")

    # Verify the organization exists and is active
    org_admin = Organization.objects.filter(org_id=org_id, active=1).first()
    if not org_admin:
        messages.error(request, "Organization not found or inactive")
        return redirect("org_admin_dashboard")

    branch_id = generate_branch_id(org_id)
    selected_state = request.POST.get("state", "")
    districts = INDIA_DATA.get(selected_state, [])
    form_data = request.POST if request.method == "POST" else {}

    if request.method == "POST" and "submit_form" in request.POST:
        branch_name = request.POST.get("branch_name", "").strip()
        admin_name = request.POST.get("branch_admin_name", "").strip()
        email = request.POST.get("email", "").strip()
        phone = request.POST.get("phone_number", "").strip()
        password = request.POST.get("password", "").strip()
        address1 = request.POST.get("address1", "").strip()
        address2 = request.POST.get("address2", "").strip()
        state = request.POST.get("state", "").strip()
        district = request.POST.get("district", "").strip()
        pincode = request.POST.get("pincode", "").strip()

        # ---------------- VALIDATION ----------------
        if not branch_name:
            messages.error(request, "Branch name is required")
        elif not admin_name:
            messages.error(request, "Branch admin name is required")
        elif not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", email):
            messages.error(request, "Enter a valid email address")
        elif not re.fullmatch(r"\d{10}", phone):
            messages.error(request, "Phone number must be 10 digits")
        elif not address1:
            messages.error(request, "Address Line 1 is required")
        elif not state:
            messages.error(request, "Please select a state")
        elif not district:
            messages.error(request, "Please select a district")
        elif not re.fullmatch(r"\d{6}", pincode):
            messages.error(request, "Pincode must be 6 digits")
        elif not re.fullmatch(
            r"^(?=.*[A-Za-z])(?=.*\d)(?=.*[@$!%*?&]).{8}$",
            password
        ):
            messages.error(
                request,
                "Password must be 8 characters with letter, number & special character"
            )
        else:
            # ✅ Store branch admin INSIDE organization document
            Branch.objects.create(
                organization=org_admin,
                branch_id=branch_id,
                branch_name=branch_name,
                branch_admin_name=admin_name,
                email=email,
                phone_number=phone,
                password=password,
                profile_picture=request.FILES.get("profile_picture"),
                address_line1=address1,
                address_line2=address2,
                state=state,
                district=district,
                pincode=pincode,
                admin_type=3,
                created_by_type=2,
                active=1,
                created_at=datetime.now()
            )
            
            messages.success(request, "Branch Admin created successfully ✅")
            return redirect("create_branch_admin")

    return render(request, "create_branch_admin.html", {
        "branch_id": branch_id,
        "states": INDIA_DATA.keys(),
        "districts": districts,
        "selected_state": selected_state,
        "form_data": form_data,
        "admin_type": "org",
        "org_id": org_id
    })

# ----------------- List Branch Admins -----------------
def list_branch_admins(request):
    # Get org_id from session
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Organization ID missing. Please login again.")
        return redirect("admin_login")
    
    # Fetch organization with its active branches only
    branches = Branch.objects.filter(organization__org_id=org_id, active=1)
    
    return render(request, "list_branch_admins.html", {
        "branches": branches,
        "admin_type": "org",
        "org_id": org_id
    })

# ----------------- Update Branch Admin -----------------
def update_branch_admin(request, pk):
    # Get org_id from session
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Organization ID missing. Please login again.")
        return redirect("admin_login")

    # Find the organization containing this branch
    branch_data = Branch.objects.filter(pk=pk, organization__org_id=org_id).first()
    
    if not branch_data:
        messages.error(request, "Branch not found")
        return redirect("list_branch_admins")

    # Handle address dictionary safely
    selected_state = request.POST.get("state", branch_data.state)
    districts = INDIA_DATA.get(selected_state, [])

    if request.method == "POST":
        branch_data.branch_name = request.POST.get("branch_name", "").strip()
        branch_data.branch_admin_name = request.POST.get("branch_admin_name", "").strip()
        branch_data.email = request.POST.get("email", "").strip()
        branch_data.phone_number = request.POST.get("phone_number", "").strip()
        branch_data.address_line1 = request.POST.get("address1", "").strip()
        branch_data.address_line2 = request.POST.get("address2", "").strip()
        branch_data.state = request.POST.get("state", "").strip()
        branch_data.district = request.POST.get("district", "").strip()
        branch_data.pincode = request.POST.get("pincode", "").strip()

        # -------- VALIDATIONS --------
        if not branch_data.branch_name:
            messages.error(request, "Branch name is required")
            return render(request, "update_branch_admin.html", {
                "branch_data": branch_data, "address": branch_data, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "org", "org_id": org_id
            })
        elif not branch_data.branch_admin_name:
            messages.error(request, "Branch admin name is required")
            return render(request, "update_branch_admin.html", {
                "branch_data": branch_data, "address": branch_data, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "org", "org_id": org_id
            })
        elif not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", branch_data.email):
            messages.error(request, "Enter a valid email address")
            return render(request, "update_branch_admin.html", {
                "branch_data": branch_data, "address": branch_data, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "org", "org_id": org_id
            })
        elif not re.fullmatch(r"\d{10}", branch_data.phone_number):
            messages.error(request, "Phone number must be 10 digits")
            return render(request, "update_branch_admin.html", {
                "branch_data": branch_data, "address": branch_data, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "org", "org_id": org_id
            })
        elif not branch_data.address_line1:
            messages.error(request, "Address Line 1 is required")
            return render(request, "update_branch_admin.html", {
                "branch_data": branch_data, "address": branch_data, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "org", "org_id": org_id
            })
        elif not branch_data.state:
            messages.error(request, "Please select a state")
            return render(request, "update_branch_admin.html", {
                "branch_data": branch_data, "address": branch_data, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "org", "org_id": org_id
            })
        elif not branch_data.district:
            messages.error(request, "Please select a district")
            return render(request, "update_branch_admin.html", {
                "branch_data": branch_data, "address": branch_data, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "org", "org_id": org_id
            })
        elif not re.fullmatch(r"\d{6}", branch_data.pincode):
            messages.error(request, "Pincode must be 6 digits")
            return render(request, "update_branch_admin.html", {
                "branch_data": branch_data, "address": branch_data, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "org", "org_id": org_id
            })

        if "profile_picture" in request.FILES:
            branch_data.profile_picture = request.FILES["profile_picture"]

        # Password Update Logic
        new_password = request.POST.get("new_password", "").strip()
        confirm_password = request.POST.get("confirm_password", "").strip()

        if new_password:
            if new_password != confirm_password:
                messages.error(request, "Passwords do not match")
                return render(request, "update_branch_admin.html", {
                    "branch_data": branch_data, "address": branch_data, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "org", "org_id": org_id
                })
            
            if not re.fullmatch(r"^(?=.*[A-Za-z])(?=.*\d)(?=.*[@$!%*?&]).{8}$", new_password):
                messages.error(request, "Password must be 8 characters with letter, number & special character")
                return render(request, "update_branch_admin.html", {
                    "branch_data": branch_data, "address": branch_data, "states": INDIA_DATA.keys(), "districts": districts, "selected_state": selected_state, "admin_type": "org", "org_id": org_id
                })
            branch_data.password = new_password

        branch_data.modified_by_type = 2  # Org Admin
        branch_data.save()

        messages.success(request, "Branch Admin updated successfully")
        return redirect("list_branch_admins")

    return render(request, "update_branch_admin.html", {
        "branch_data": branch_data,
        "address": branch_data, # Template expects address object for fields like address_line1
        "states": INDIA_DATA.keys(),
        "districts": districts,
        "selected_state": selected_state,
        "admin_type": "org",
        "org_id": org_id
    })

# ----------------- Delete Branch Admin -----------------
def delete_branch_admin(request, pk):
    # Get org_id from session
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Organization ID missing. Please login again.")
        return redirect("admin_login")
    
    # Soft delete: Set active to 0 instead of removing from array
    branch = Branch.objects.filter(pk=pk, organization__org_id=org_id).first()
    
    if branch:
        branch.active = 0
        branch.modified_by_type = 2  # Org Admin
        branch.save()
        messages.success(request, "Branch Admin deleted successfully")
    else:
        messages.error(request, "Branch Admin not found or not authorized")
    
    return redirect("list_branch_admins")

# ----------------- Create Staff -----------------
# ----------------- Create Staff -----------------
def create_staff(request):
    # Get session data
    admin_type = request.session.get("admin_type")
    org_id = request.session.get("org_id")
    
    if not org_id:
        messages.error(request, "Organization ID missing. Please login again.")
        return redirect("admin_login")

    # Verify organization exists and is active
    org = Organization.objects.filter(org_id=org_id, active=1).first()
    if not org:
        messages.error(request, "Organization not found or inactive")
        if admin_type == "org":
            return redirect("org_admin_dashboard")
        else:
            return redirect("branch_admin_dashboard")
    
    # Get branches based on admin type
    if admin_type == "branch":
        # Branch admin can only see their own branch
        branch_id = request.session.get("branch_id")
        branches = Branch.objects.filter(branch_id=branch_id, organization__org_id=org_id, active=1)
    else:
        # Organization admin can see all active branches
        branches = Branch.objects.filter(organization=org, active=1)

    form_data = request.POST if request.method == "POST" else {}

    if request.method == "POST":
        name = request.POST.get("staff_name", "").strip()
        role = request.POST.get("role")
        email = request.POST.get("email", "").strip()
        phone = request.POST.get("phone_number", "").strip()
        password = request.POST.get("password", "").strip()

        # Resolve Branch Object
        branch_obj = None
        if admin_type == "branch":
            # For Branch Admin, use the session's branch_id and org_id to ensure uniqueness
            session_branch_id = request.session.get("branch_id")
            branch_obj = Branch.objects.filter(branch_id=session_branch_id, organization__org_id=org_id, active=1).first()
        else:
            # For Org Admin, use the posted branch_id
            post_branch_id = request.POST.get("branch_id")
            if post_branch_id:
                branch_obj = Branch.objects.filter(id=post_branch_id, active=1).first()

        # ---------------- VALIDATION ----------------
        if not name:
            messages.error(request, "Staff name is required")
        elif role not in ["security", "transport"]:
            messages.error(request, "Please select a role")
        elif not branch_obj:
            messages.error(request, "Please select a valid branch")
        elif not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", email):
            messages.error(request, "Enter a valid email")
        elif not re.fullmatch(r"\d{10}", phone):
            messages.error(request, "Phone number must be 10 digits")
        elif not re.fullmatch(r"^(?=.*[A-Za-z])(?=.*\d)(?=.*[@$!%*?&]).{8}$", password):
            messages.error(request, "Password must be 8 chars with letter, number & special char")
        else:
            # Determine admin_type based on role
            admin_type_val = 5 if role == "security" else 4

            # Determine creator type and ID
            if admin_type == "branch":
                creator_type = 3  # Branch admin type
                creator_id = request.session.get("branch_id")  # Branch admin ID
            else:
                creator_type = 2  # Organization admin type
                creator_id = org_id  # Organization ID

            Staff.objects.create(
                name=name,
                email=email,
                phone_number=phone,
                password=password,
                profile_picture=request.FILES.get("profile_picture"),
                branch=branch_obj,
                role=role,
                created_by_type=creator_type,
                created_by_id=creator_id,
                active=1,
                created_at=datetime.now(),
                admin_type=admin_type_val
            )

            messages.success(request, "Staff created successfully ✅")
            
            # Redirect based on admin type
            if admin_type == "branch":
                if role == "security":
                    return redirect("branch_list_security")
                else:
                    return redirect("branch_list_transport")
            else:
                return redirect("create_staff")

    # Determine template based on admin type
    if admin_type == "branch":
        template_name = "branch_create_staff.html"
    else:
        template_name = "create_staff.html"

    return render(request, template_name, {
        "branches": branches,
        "form_data": form_data,
        "admin_type": admin_type,
        "org_id": org_id
    })
# ================== SECURITY STAFF LIST, UPDATE, DELETE ==================

def list_security(request):
    # Get org_id from session
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Organization ID missing. Please login again.")
        return redirect("admin_login")
    
    # Fetch active security staff for this organization only
    # Normalized query: Filter by branch__organization__org_id
    security_staff = Staff.objects.filter(
        branch__organization__org_id=org_id, 
        role='security', 
        active=1
    ).select_related('branch')

    for staff in security_staff:
        # Add branch_name attribute for template
        staff.branch_name = staff.branch.branch_name
    
    return render(request, "list_security.html", {
        "security_staff": security_staff,
        "admin_type": "org",
        "org_id": org_id
    })

def delete_security(request, staff_id):
    # Get org_id from session
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Organization ID missing. Please login again.")
        return redirect("admin_login")
    
    # Soft delete: Set active to 0 instead of actual delete
    staff = Staff.objects.filter(
        id=staff_id, 
        branch__organization__org_id=org_id,
        role='security'
    ).first()
    
    if staff:
        staff.active = 0
        staff.modified_by_type = 3 if request.session.get("admin_type") == "branch" else 2
        staff.save()
        messages.success(request, "Security staff deleted successfully")
    else:
        messages.error(request, "Security staff not found or not authorized")
    
    return redirect("list_security")

# ----------------- Update Security Staff -----------------
def update_security(request, staff_id):
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Session expired")
        return redirect("admin_login")

    staff = Staff.objects.filter(
        id=staff_id,
        branch__organization__org_id=org_id,
        role='security'
    ).first()
    if not staff:
        messages.error(request, "Staff not found")
        return redirect("list_security")

    # Get branches for dropdown
    branches = Branch.objects.filter(organization__org_id=org_id, active=1)

    if request.method == "POST":
        name = request.POST.get("staff_name", "").strip()
        email = request.POST.get("email", "").strip()
        phone = request.POST.get("phone_number", "").strip()
        branch_id = request.POST.get("branch_id")

        # -------- VALIDATIONS --------
        if not name:
            messages.error(request, "Staff name is required")
        elif not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", email):
            messages.error(request, "Enter a valid email")
        elif not re.fullmatch(r"\d{10}", phone):
            messages.error(request, "Phone number must be 10 digits")
        elif not branch_id or not Branch.objects.filter(id=branch_id, active=1).exists():
            messages.error(request, "Please select a valid branch")
        else:
            staff.name = name
            staff.email = email
            staff.phone_number = phone
            # Update branch FK
            staff.branch = get_object_or_404(Branch, id=branch_id)

            if "profile_picture" in request.FILES:
                staff.profile_picture = request.FILES["profile_picture"]

            # Password Update Logic
            new_password = request.POST.get("new_password", "").strip()
            confirm_password = request.POST.get("confirm_password", "").strip()

            if new_password:
                if new_password != confirm_password:
                    messages.error(request, "Passwords do not match")
                    return render(request, "update_security.html", {
                        "staff": staff, "branches": branches, "org_id": org_id, "admin_type": "org"
                    })

                if not re.fullmatch(r"^(?=.*[A-Za-z])(?=.*\d)(?=.*[@$!%*?&]).{8}$", new_password):
                    messages.error(request, "Password must be 8 characters with letter, number & special character")
                    return render(request, "update_security.html", {
                        "staff": staff, "branches": branches, "org_id": org_id, "admin_type": "org"
                    })
                staff.password = new_password

            staff.modified_by_type = 3 if request.session.get("admin_type") == "branch" else 2
            staff.save()

            messages.success(request, "Security staff updated successfully")
            return redirect("list_security")

    return render(request, "update_security.html", {
        "staff": staff,
        "branches": branches,
        "org_id": org_id,
        "admin_type": "org"
    })

# ================== TRANSPORT STAFF LIST, UPDATE, DELETE ==================

def list_transport(request):
    # Get org_id from session
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Organization ID missing. Please login again.")
        return redirect("admin_login")
    
    # Fetch active transport staff for this organization only using ORM
    # Normalized query: Filter by branch__organization__org_id
    transport_staff = Staff.objects.filter(
        branch__organization__org_id=org_id, 
        role='transport', 
        active=1
    ).select_related('branch')

    for staff in transport_staff:
        # Add branch_name attribute for template
        staff.branch_name = staff.branch.branch_name
    
    return render(request, "list_transport.html", {
        "transport_staff": transport_staff,
        "admin_type": "org",
        "org_id": org_id
    })

def delete_transport(request, staff_id):
    # Get org_id from session
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Organization ID missing. Please login again.")
        return redirect("admin_login")
    
    # Soft delete: Set active to 0 instead of actual delete
    staff = Staff.objects.filter(
        id=staff_id, 
        branch__organization__org_id=org_id,
        role='transport'
    ).first()
    
    if staff:
        staff.active = 0
        staff.modified_by_type = 3 if request.session.get("admin_type") == "branch" else 2
        staff.save()
        messages.success(request, "Transport staff deleted successfully")
    else:
        messages.error(request, "Transport staff not found or not authorized")
    
    return redirect("list_transport")

# ----------------- Update Transport Staff -----------------
def update_transport(request, staff_id):
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Session expired")
        return redirect("admin_login")

    staff = Staff.objects.filter(
        id=staff_id, 
        branch__organization__org_id=org_id,
        role='transport'
    ).first()
    if not staff:
        messages.error(request, "Staff not found")
        return redirect("list_transport")

    # Get branches for dropdown
    branches = Branch.objects.filter(organization__org_id=org_id, active=1)

    if request.method == "POST":
        staff.name = request.POST.get("staff_name", "").strip()
        staff.email = request.POST.get("email", "").strip()
        staff.phone_number = request.POST.get("phone_number", "").strip()
        # Update branch FK
        staff.branch = get_object_or_404(Branch, id=request.POST.get("branch_id"))
        
        if "profile_picture" in request.FILES:
            staff.profile_picture = request.FILES["profile_picture"]
            
        # Password Update Logic
        new_password = request.POST.get("new_password", "").strip()
        confirm_password = request.POST.get("confirm_password", "").strip()

        if new_password:
            if new_password != confirm_password:
                messages.error(request, "Passwords do not match")
                return render(request, "update_transport.html", {
                    "staff": staff, "branches": branches, "org_id": org_id, "admin_type": "org"
                })
            
            if not re.fullmatch(r"^(?=.*[A-Za-z])(?=.*\d)(?=.*[@$!%*?&]).{8}$", new_password):
                messages.error(request, "Password must be 8 characters with letter, number & special character")
                return render(request, "update_transport.html", {
                    "staff": staff, "branches": branches, "org_id": org_id, "admin_type": "org"
                })
            staff.password = new_password

        staff.modified_by_type = 3 if request.session.get("admin_type") == "branch" else 2
        staff.save()

        messages.success(request, "Transport staff updated successfully")
        return redirect("list_transport")

    return render(request, "update_transport.html", {
        "staff": staff,
        "branches": branches,
        "org_id": org_id,
        "admin_type": "org"
    })

# ----------------- Branch Admin: List Security Staff -----------------
def branch_list_security(request):
    # Get session data
    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")
    
    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")
    
    # Fetch security staff for this specific branch only
    security_staff = Staff.objects.filter(
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id,
        role='security',
        active=1
    ).select_related('branch')
    
    return render(request, "branch_list_security.html", {
        "security_staff": security_staff,
        "admin_type": "branch"
    })

# ----------------- Branch Admin: List Transport Staff -----------------
def branch_list_transport(request):
    # Get session data
    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")
    
    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")
    
    # Fetch transport staff for this specific branch only
    transport_staff = Staff.objects.filter(
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id,
        role='transport',
        active=1
    ).select_related('branch')
    
    return render(request, "branch_list_transport.html", {
        "transport_staff": transport_staff,
        "admin_type": "branch"
    })

# ----------------- Branch Admin: Update Security Staff -----------------
def branch_update_security(request, staff_id):
    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")
    
    if not branch_id or not org_id:
        messages.error(request, "Session expired")
        return redirect("admin_login")

    staff = Staff.objects.filter(
        id=staff_id,
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id,
        role='security'
    ).first()
    
    if not staff:
        messages.error(request, "Staff not found or not authorized")
        return redirect("branch_list_security")

    if request.method == "POST":
        name = request.POST.get("staff_name", "").strip()
        email = request.POST.get("email", "").strip()
        phone = request.POST.get("phone_number", "").strip()

        # -------- VALIDATIONS --------
        if not name:
            messages.error(request, "Staff name is required")
            return render(request, "branch_update_security.html", {
                "staff": staff, "admin_type": "branch"
            })
        elif not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", email):
            messages.error(request, "Enter a valid email")
            return render(request, "branch_update_security.html", {
                "staff": staff, "admin_type": "branch"
            })
        elif not re.fullmatch(r"\d{10}", phone):
            messages.error(request, "Phone number must be 10 digits")
            return render(request, "branch_update_security.html", {
                "staff": staff, "admin_type": "branch"
            })
        else:
            staff.name = name
            staff.email = email
            staff.phone_number = phone

            if "profile_picture" in request.FILES:
                staff.profile_picture = request.FILES["profile_picture"]

            # Password Update Logic
            new_password = request.POST.get("new_password", "").strip()
            confirm_password = request.POST.get("confirm_password", "").strip()

            if new_password:
                if new_password != confirm_password:
                    messages.error(request, "Passwords do not match")
                    return render(request, "branch_update_security.html", {
                        "staff": staff, "admin_type": "branch"
                    })

                if not re.fullmatch(r"^(?=.*[A-Za-z])(?=.*\d)(?=.*[@$!%*?&]).{8}$", new_password):
                    messages.error(request, "Password must be 8 characters with letter, number & special character")
                    return render(request, "branch_update_security.html", {
                        "staff": staff, "admin_type": "branch"
                    })
                staff.password = new_password

            staff.modified_by_type = 3  # Modified by branch admin
            staff.save()

            messages.success(request, "Security staff updated successfully")
            return redirect("branch_list_security")

    return render(request, "branch_update_security.html", {
        "staff": staff,
        "admin_type": "branch"
    })

# ----------------- Branch Admin: Update Transport Staff -----------------
def branch_update_transport(request, staff_id):
    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")
    
    if not branch_id or not org_id:
        messages.error(request, "Session expired")
        return redirect("admin_login")

    staff = Staff.objects.filter(
        id=staff_id,
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id,
        role='transport'
    ).first()
    
    if not staff:
        messages.error(request, "Staff not found or not authorized")
        return redirect("branch_list_transport")

    if request.method == "POST":
        name = request.POST.get("staff_name", "").strip()
        email = request.POST.get("email", "").strip()
        phone = request.POST.get("phone_number", "").strip()

        # -------- VALIDATIONS --------
        if not name:
            messages.error(request, "Staff name is required")
            return render(request, "branch_update_transport.html", {
                "staff": staff, "admin_type": "branch"
            })
        elif not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", email):
            messages.error(request, "Enter a valid email")
            return render(request, "branch_update_transport.html", {
                "staff": staff, "admin_type": "branch"
            })
        elif not re.fullmatch(r"\d{10}", phone):
            messages.error(request, "Phone number must be 10 digits")
            return render(request, "branch_update_transport.html", {
                "staff": staff, "admin_type": "branch"
            })
        else:
            staff.name = name
            staff.email = email
            staff.phone_number = phone

            if "profile_picture" in request.FILES:
                staff.profile_picture = request.FILES["profile_picture"]

            # Password Update Logic
            new_password = request.POST.get("new_password", "").strip()
            confirm_password = request.POST.get("confirm_password", "").strip()

            if new_password:
                if new_password != confirm_password:
                    messages.error(request, "Passwords do not match")
                    return render(request, "branch_update_transport.html", {
                        "staff": staff, "admin_type": "branch"
                    })

                if not re.fullmatch(r"^(?=.*[A-Za-z])(?=.*\d)(?=.*[@$!%*?&]).{8}$", new_password):
                    messages.error(request, "Password must be 8 characters with letter, number & special character")
                    return render(request, "branch_update_transport.html", {
                        "staff": staff, "admin_type": "branch"
                    })
                staff.password = new_password

            staff.modified_by_type = 3  # Modified by branch admin
            staff.save()

            messages.success(request, "Transport staff updated successfully")
            return redirect("branch_list_transport")

    return render(request, "branch_update_transport.html", {
        "staff": staff,
        "admin_type": "branch"
    })

# ----------------- Branch Admin: Delete Security Staff -----------------
def branch_delete_security(request, staff_id):
    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")
    
    if not branch_id or not org_id:
        messages.error(request, "Session expired")
        return redirect("admin_login")
    
    staff = Staff.objects.filter(
        id=staff_id,
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id,
        role='security'
    ).first()
    
    if staff:
        staff.active = 0
        staff.modified_by_type = 3  # Modified by branch admin
        staff.save()
        messages.success(request, "Security staff deleted successfully")
    else:
        messages.error(request, "Security staff not found or not authorized")
    
    return redirect("branch_list_security")

# ----------------- Branch Admin: Delete Transport Staff -----------------
def branch_delete_transport(request, staff_id):
    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired")
        return redirect("admin_login")

    staff = Staff.objects.filter(
        id=staff_id,
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id,
        role='transport'
    ).first()

    if staff:
        staff.active = 0
        staff.modified_by_type = 3  # Modified by branch admin
        staff.save()
        messages.success(request, "Transport staff deleted successfully")
    else:
        messages.error(request, "Transport staff not found or not authorized")

    return redirect("branch_list_transport")

def action_on_transport(request, staff_id, action):
    if request.session.get("admin_type") != "branch":
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired")
        return redirect("admin_login")

    staff = Staff.objects.filter(
        id=staff_id,
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id,
        role='transport'
    ).first()

    if not staff:
        messages.error(request, "Transport staff not found or not authorized")
        return redirect("branch_list_transport")

    # Based on action, redirect to appropriate page with transport_id parameter
    if action == "create_owner":
        return redirect(reverse('add_owner') + f'?transport_id={staff_id}')
    elif action == "create_driver":
        return redirect(reverse('add_driver') + f'?transport_id={staff_id}')
    elif action == "create_vehicle":
        return redirect(reverse('add_vehicle_info') + f'?transport_id={staff_id}')
    elif action == "register_vehicle":
        return redirect(reverse('register_vehicle') + f'?transport_id={staff_id}')
    elif action == "view_drivers":
        return redirect(reverse('transport_drivers') + f'?transport_id={staff_id}')
    elif action == "view_owners":
        return redirect(reverse('transport_owners') + f'?transport_id={staff_id}')
    elif action == "view_vehicles":
        return redirect(reverse('transport_vehicles') + f'?transport_id={staff_id}')
    elif action == "edit_drivers":
        return redirect(reverse('transport_drivers') + f'?transport_id={staff_id}&mode=edit')
    elif action == "edit_owners":
        return redirect(reverse('transport_owners') + f'?transport_id={staff_id}&mode=edit')
    elif action == "edit_vehicles":
        return redirect(reverse('transport_vehicles') + f'?transport_id={staff_id}&mode=edit')
    elif action == "delete_drivers":
        return redirect(reverse('transport_drivers') + f'?transport_id={staff_id}&mode=delete')
    elif action == "delete_owners":
        return redirect(reverse('transport_owners') + f'?transport_id={staff_id}&mode=delete')
    elif action == "delete_vehicles":
        return redirect(reverse('transport_vehicles') + f'?transport_id={staff_id}&mode=delete')
    elif action == "view_registered_vehicles":
        return redirect(reverse('vehicle_list') + f'?transport_id={staff_id}')
    elif action == "registered_vehicle":
        return redirect(reverse('vehicle_list') + f'?transport_id={staff_id}')
    else:
        messages.error(request, "Invalid action")
        return redirect("branch_list_transport")

# ------------------ VEHICLE MANAGEMENT (TRANSPORT) ------------------

def add_owner(request):
    if request.session.get("admin_type") not in ["transport", "branch"]:
        return redirect("admin_login")
    if request.method == "POST":
        branch_id = request.session.get("branch_id")
        org_id = request.session.get("org_id")
        staff_id = request.session.get("staff_id")

        branch = Branch.objects.filter(branch_id=branch_id, organization__org_id=org_id).first()

        transport_id = request.GET.get('transport_id')
        admin_type = request.session.get("admin_type")

        staff = None
        created_by_type = 3  # branch

        if transport_id:
            # Creating for a specific transport
            transport_staff = Staff.objects.filter(id=transport_id, branch=branch, role='transport').first()
            if transport_staff:
                staff = transport_staff
                created_by_type = 3  # branch created for transport
            else:
                messages.error(request, "Invalid transport staff")
                return redirect("branch_list_transport")
        else:
            if admin_type == "transport":
                staff = Staff.objects.filter(id=staff_id).first()
                created_by_type = 4  # transport

        created_by_branch = None
        if created_by_type == 3:
            created_by_branch = branch.branch_name

        VehicleOwner.objects.create(
            owner_name=request.POST.get("owner_name"),
            mobile_number=request.POST.get("mobile_number"),
            address=request.POST.get("address"),
            email=request.POST.get("email"),
            owner_image=request.FILES.get("owner_image"),
            owner_license_image=request.FILES.get("owner_license_image"),
            branch=branch,
            organization=branch.organization,
            created_by=staff,
            created_by_type=created_by_type,
            created_by_branch=created_by_branch,
        )
        messages.success(request, "Vehicle Owner Added Successfully")
        if transport_id:
            return redirect(reverse('register_vehicle') + f'?transport_id={transport_id}')
        else:
            return redirect("register_vehicle")
    return render(request, "add_owner.html", {"admin_type": request.session.get("admin_type")})

def add_driver(request):
    if request.session.get("admin_type") not in ["transport", "branch"]:
        return redirect("admin_login")
    if request.method == "POST":
        branch_id = request.session.get("branch_id")
        org_id = request.session.get("org_id")
        staff_id = request.session.get("staff_id")

        branch = Branch.objects.filter(branch_id=branch_id, organization__org_id=org_id).first()
        
        transport_id = request.GET.get('transport_id')
        admin_type = request.session.get("admin_type")
        
        staff = None
        created_by_type = 3  # branch

        if transport_id:
            # Creating for a specific transport
            transport_staff = Staff.objects.filter(id=transport_id, branch=branch, role='transport').first()
            if transport_staff:
                staff = transport_staff
                created_by_type = 3  # branch created for transport
            else:
                messages.error(request, "Invalid transport staff")
                return redirect("branch_list_transport")
        else:
            if admin_type == "transport":
                staff = Staff.objects.filter(id=staff_id).first()
                created_by_type = 4  # transport

        created_by_branch = None
        if created_by_type == 3:
            created_by_branch = branch.branch_name

        Driver.objects.create(
            driver_name=request.POST.get("driver_name"),
            mobile_number=request.POST.get("mobile_number"),
            email=request.POST.get("email"),
            license_image=request.FILES.get("license_image"),
            driver_image=request.FILES.get("driver_image"),
            branch=branch,
            organization=branch.organization,
            created_by=staff,
            created_by_type=created_by_type,
            created_by_branch=created_by_branch,
        )
        messages.success(request, "Driver Added Successfully")
        if transport_id:
            return redirect(reverse('register_vehicle') + f'?transport_id={transport_id}')
        else:
            return redirect("register_vehicle")
    return render(request, "add_driver.html", {"admin_type": request.session.get("admin_type")})

def add_vehicle_info(request):
    if request.session.get("admin_type") not in ["transport", "branch"]:
        return redirect("admin_login")
    if request.method == "POST":
        branch_id = request.session.get("branch_id")
        org_id = request.session.get("org_id")
        staff_id = request.session.get("staff_id")

        branch = Branch.objects.filter(branch_id=branch_id, organization__org_id=org_id).first()
        
        transport_id = request.GET.get('transport_id')
        admin_type = request.session.get("admin_type")
        
        staff = None
        created_by_type = 3  # branch

        if transport_id:
            # Creating for a specific transport
            transport_staff = Staff.objects.filter(id=transport_id, branch=branch, role='transport').first()
            if transport_staff:
                staff = transport_staff
                created_by_type = 3  # branch created for transport
            else:
                messages.error(request, "Invalid transport staff")
                return redirect("branch_list_transport")
        else:
            if admin_type == "transport":
                staff = Staff.objects.filter(id=staff_id).first()
                created_by_type = 4  # transport

        created_by_branch = None
        if created_by_type == 3:
            created_by_branch = branch.branch_name

        VehicleInfo.objects.create(
            vehicle_number_plate=request.POST.get("vehicle_number_plate"),
            vehicle_model=request.POST.get("vehicle_model"),
            vehicle_type=request.POST.get("vehicle_type"),
            vehicle_image=request.FILES.get("vehicle_image"),
            branch=branch,
            organization=branch.organization,
            created_by=staff,
            created_by_type=created_by_type,
            created_by_branch=created_by_branch,
        )
        messages.success(request, "Vehicle Info Added Successfully")
        if transport_id:
            return redirect(reverse('register_vehicle') + f'?transport_id={transport_id}')
        else:
            return redirect("register_vehicle")
    return render(request, "add_vehicle_info.html", {"admin_type": request.session.get("admin_type")})

def register_vehicle(request):
    if request.session.get("admin_type") not in ["transport", "branch"]:
        return redirect("admin_login")
    
    if request.method == "POST":
        owner_id = request.POST.get("owner_id")
        driver_id = request.POST.get("driver_id")
        vehicle_info_id = request.POST.get("vehicle_info_id")
        purpose = request.POST.get("purpose")
        qr_text = request.POST.get("qr_text")
        route = request.POST.get("route")
        entry_time = request.POST.get("entry_time")
        exit_time = request.POST.get("exit_time")

        branch_id = request.session.get("branch_id")
        org_id = request.session.get("org_id")

        branch = Branch.objects.filter(branch_id=branch_id, organization__org_id=org_id).first()
        owner = VehicleOwner.objects.get(id=owner_id)
        vehicle_info = VehicleInfo.objects.get(id=vehicle_info_id)

        transport_id = request.POST.get('transport_id') or request.GET.get('transport_id')
        staff = None
        driver = None

        # Handle driver based on purpose
        if driver_id:
            driver = Driver.objects.get(id=driver_id)
        elif purpose == 'Commercial':
            messages.error(request, "Driver is required for commercial vehicles")
            if transport_id:
                return redirect(reverse('register_vehicle') + f'?transport_id={transport_id}')
            return redirect("register_vehicle")

        if transport_id and request.session.get("admin_type") == "branch":
            # Branch admin registering for a specific transport
            staff = Staff.objects.filter(id=transport_id, role='transport').first()
        elif request.session.get("admin_type") == "transport":
            staff_id = request.session.get("staff_id")
            staff = Staff.objects.filter(id=staff_id).first()

        if branch:
            # Handle empty time strings
            if not entry_time:
                entry_time = None
            if not exit_time:
                exit_time = None

            registered_by_type = 4
            registered_by_branch = None

            if request.session.get("admin_type") == "branch":
                registered_by_type = 3
                registered_by_branch = branch.branch_name

            # Generate QR Code
            qr = qrcode.make(qr_text, box_size=4)
            blob = BytesIO()
            qr.save(blob, 'PNG')

            vehicle = Vehicle.objects.create(
                owner=owner,
                driver=driver,
                vehicle_info=vehicle_info,
                purpose=purpose,
                route=route if purpose == 'Commercial' else None,
                entry_time=entry_time if purpose == 'Commercial' else None,
                exit_time=exit_time if purpose == 'Commercial' else None,
                qr_text=qr_text,
                branch=branch,
                registered_by=staff,
                registered_by_type=registered_by_type,
                registered_by_branch=registered_by_branch,
            )

            # Save QR image
            vehicle.qr_code_image.save(f'{qr_text}.png', File(blob), save=True)

            messages.success(request, "Vehicle Registered Successfully")
            if transport_id:
                return redirect(reverse('vehicle_list') + f'?transport_id={transport_id}')
            else:
                return redirect("vehicle_list")
        else:
            # This case should not happen if user is logged in correctly
            messages.error(request, "Branch not found.")
            return redirect("admin_login")

    # Fetch data for dropdowns, filtered by organization and branch
    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")

    # Filter owners, drivers, and vehicle_infos associated with vehicles in this branch
    owners = VehicleOwner.objects.filter(branch__branch_id=branch_id, organization__org_id=org_id, active=1)
    
    # Get IDs of drivers assigned to active vehicles to exclude them
    assigned_driver_ids = Vehicle.objects.filter(
        active=1, driver__isnull=False
    ).values_list('driver_id', flat=True)

    drivers = Driver.objects.filter(
        branch__branch_id=branch_id, organization__org_id=org_id, active=1
    ).exclude(id__in=assigned_driver_ids)

    # Only show vehicle infos that belong to this branch AND are NOT assigned to an active vehicle
    vehicle_infos = VehicleInfo.objects.filter(
        branch__branch_id=branch_id,
        organization__org_id=org_id,
        active=1
    ).exclude(vehicle__active=1)

    transport_id = request.GET.get('transport_id')
    if request.session.get("admin_type") == "transport":
        staff_id = request.session.get("staff_id")
        owners = owners.filter(created_by_id=staff_id)
        drivers = drivers.filter(created_by_id=staff_id)
        vehicle_infos = vehicle_infos.filter(created_by_id=staff_id)
    elif transport_id and request.session.get("admin_type") == "branch":
        owners = owners.filter(created_by_id=transport_id)
        drivers = drivers.filter(created_by_id=transport_id)
        vehicle_infos = vehicle_infos.filter(created_by_id=transport_id)

    return render(request, "register_vehicle.html", {
        "owners": owners,
        "drivers": drivers,
        "vehicle_infos": vehicle_infos,
        "admin_type": request.session.get("admin_type")
    })

def update_vehicle(request, vehicle_id):
    admin_type = request.session.get("admin_type")
    if admin_type not in ["transport", "branch"]:
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    staff_id = request.session.get("staff_id")

    if admin_type == 'transport':
        vehicle = get_object_or_404(Vehicle, id=vehicle_id, registered_by_id=staff_id)
    else:  # branch admin
        vehicle = get_object_or_404(Vehicle, id=vehicle_id, branch__branch_id=branch_id)
    
    if request.method == "POST":
        # Update related objects
        if vehicle.vehicle_info:
            vehicle.vehicle_info.vehicle_number_plate = request.POST.get("vehicle_number")
            vehicle.vehicle_info.vehicle_type = request.POST.get("vehicle_type")
            if admin_type == 'branch':
                vehicle.vehicle_info.modified_by_type = 3
                vehicle.vehicle_info.modified_by_id = branch_id
            else:
                vehicle.vehicle_info.modified_by_type = 4
                vehicle.vehicle_info.modified_by_id = staff_id
            vehicle.vehicle_info.save()
        
        if vehicle.owner:
            vehicle.owner.owner_name = request.POST.get("owner_name")
            vehicle.owner.mobile_number = request.POST.get("owner_phone")
            if "owner_license_image" in request.FILES:
                vehicle.owner.owner_license_image = request.FILES["owner_license_image"]
            if admin_type == 'branch':
                vehicle.owner.modified_by_type = 3
                vehicle.owner.modified_by_id = branch_id
            else:
                vehicle.owner.modified_by_type = 4
                vehicle.owner.modified_by_id = staff_id
            vehicle.owner.save()
            
        if vehicle.driver:
            vehicle.driver.driver_name = request.POST.get("driver_name")
            if "driving_license_img" in request.FILES:
                vehicle.driver.license_image = request.FILES["driving_license_img"]
            vehicle.driver.save()
            if admin_type == 'branch':
                vehicle.driver.modified_by_type = 3
                vehicle.driver.modified_by_id = branch_id
            else:
                vehicle.driver.modified_by_type = 4
                vehicle.driver.modified_by_id = staff_id
            vehicle.driver.save()
            
        # Update Purpose and Commercial Fields
        vehicle.purpose = request.POST.get("purpose")
        if vehicle.purpose == 'Commercial':
            vehicle.route = request.POST.get("route")
            entry_time = request.POST.get("entry_time")
            exit_time = request.POST.get("exit_time")
            vehicle.entry_time = entry_time if entry_time else None
            vehicle.exit_time = exit_time if exit_time else None
        else:
            vehicle.route = None
            vehicle.entry_time = None
            vehicle.exit_time = None

        vehicle.qr_text = request.POST.get("vehicle_qr_code")
            
        vehicle.save()
        messages.success(request, "Vehicle Updated Successfully")
        if admin_type == 'branch' and vehicle.registered_by and vehicle.registered_by.role == 'transport':
            return redirect(reverse('vehicle_list') + f'?transport_id={vehicle.registered_by.id}')
        else:
            return redirect("vehicle_list")
        
    return render(request, "update_vehicle.html", {"vehicle": vehicle})

def vehicle_list(request):
    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")
    # Show only active vehicles
    vehicles = Vehicle.objects.filter(branch__branch_id=branch_id, branch__organization__org_id=org_id, active=1).select_related('vehicle_info', 'branch')

    # RBAC
    if request.session.get("admin_type") == 'transport':
        staff_id = request.session.get("staff_id")
        vehicles = vehicles.filter(registered_by_id=staff_id)
    else:
        # Branch admin: filter by transport_id if provided
        transport_id = request.GET.get('transport_id')
        if transport_id:
            vehicles = vehicles.filter(registered_by_id=transport_id)

    vehicles = list(vehicles)  # Convert to list to ensure attributes persist
    for vehicle in vehicles:
        if vehicle.vehicle_info:  # Check if vehicle_info exists
            if vehicle.is_inside:
                latest_entry = VehicleLog.objects.filter(vehicle_number=vehicle.vehicle_info.vehicle_number_plate, scan_type='entry', branch=vehicle.branch).order_by('-timestamp').first()
                if latest_entry:
                    duration_seconds = (timezone.now() - latest_entry.timestamp).total_seconds()
                    vehicle.duration_hours = duration_seconds / 3600
                else:
                    vehicle.duration_hours = 0
            else:
                latest_exit = VehicleLog.objects.filter(vehicle_number=vehicle.vehicle_info.vehicle_number_plate, scan_type='exit', branch=vehicle.branch).order_by('-timestamp').first()
                if latest_exit:
                    corresponding_entry = VehicleLog.objects.filter(vehicle_number=vehicle.vehicle_info.vehicle_number_plate, scan_type='entry', branch=vehicle.branch, timestamp__lt=latest_exit.timestamp).order_by('-timestamp').first()
                    if corresponding_entry:
                        duration_seconds = (latest_exit.timestamp - corresponding_entry.timestamp).total_seconds()
                        vehicle.duration_hours = duration_seconds / 3600
                    else:
                        vehicle.duration_hours = 0
                else:
                    vehicle.duration_hours = 0
        else:
            vehicle.duration_hours = 0  # Default value when vehicle_info is None

        # Add Created By Display Logic
        if vehicle.registered_by_type == 3:  # Created by Branch Admin
            if vehicle.registered_by:  # Created FOR a transport staff
                vehicle.created_by_display = f"{vehicle.registered_by.name} (by {vehicle.registered_by_branch})"
            else:  # Created for the branch itself
                vehicle.created_by_display = f"{vehicle.registered_by_branch} (Branch Admin)"
        elif vehicle.registered_by:
            vehicle.created_by_display = vehicle.registered_by.name
        else:
            vehicle.created_by_display = "Unknown"

    return render(request, "vehicle_list.html", {"vehicles": vehicles, "admin_type": request.session.get("admin_type")})

def delete_registered_vehicle(request, vehicle_id):
    admin_type = request.session.get("admin_type")
    if admin_type not in ["transport", "branch"]:
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    staff_id = request.session.get("staff_id")

    # Determine redirect URL before deletion
    vehicle_check = get_object_or_404(Vehicle, id=vehicle_id)
    if admin_type == 'branch' and vehicle_check.registered_by and vehicle_check.registered_by.role == 'transport':
        redirect_url = reverse('vehicle_list') + f'?transport_id={vehicle_check.registered_by.id}'
    else:
        redirect_url = reverse('vehicle_list')
    
    if admin_type == 'transport':
        vehicle = get_object_or_404(Vehicle, id=vehicle_id, registered_by_id=staff_id, active=1)
    else:  # branch admin
        vehicle = get_object_or_404(Vehicle, id=vehicle_id, branch__branch_id=branch_id, active=1)

    if admin_type == 'branch' and vehicle.registered_by and vehicle.active == 1:
        admin_name = request.session.get('admin_name', 'A branch admin')
        plate = vehicle.vehicle_info.vehicle_number_plate if vehicle.vehicle_info else "Unknown"
        message = f"The vehicle '{plate}' was deleted by {admin_name}."
        Notification.objects.create(recipient=vehicle.registered_by, message=message)

    # Soft delete and disassociate using update() to ensure DB consistency
    Vehicle.objects.filter(pk=vehicle.pk).update(
        active=0,
        vehicle_info=None,
        driver=None,
        owner=None
    )

    messages.success(request, "Vehicle deleted successfully")
    return redirect(redirect_url)

def scan_vehicle(request):
    if request.session.get("admin_type") != "security":
        return redirect("admin_login")

    # Get scan type (entry/exit) from URL parameter, default to 'entry'
    scan_type = request.GET.get("type", "entry")
    context = {"scan_type": scan_type, "admin_type": "security"}

    if request.method == "POST":
        if "report_vehicle" in request.POST:
            vehicle_number = request.POST.get("vehicle_number")
            notes = request.POST.get("notes")
            audio_note = request.FILES.get("audio_note")
            branch_id = request.session.get("branch_id")
            branch = Branch.objects.filter(branch_id=branch_id, organization__org_id=org_id).first()
            
            VehicleLog.objects.create(
                vehicle_number=vehicle_number,
                scan_type=scan_type,
                notes=notes,
                audio_note=audio_note,
                branch=branch
            )
            messages.info(request, "⚠️ Vehicle Reported to Admin successfully.")

    return render(request, "scan_vehicle.html", context)

def guest_register(request):
    staff_id = request.session.get("staff_id")
    if not staff_id:
        messages.error(request, "Staff information not found in session.")
        return redirect("security_dashboard")

    try:
        staff = Staff.objects.filter(id=staff_id).first()
        if not staff or not staff.branch:
            raise Branch.DoesNotExist
        branch = staff.branch
    except Branch.DoesNotExist:
        messages.error(request, "Branch not found.")
        return redirect("security_dashboard")

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        mobile_number = request.POST.get("mobile_number", "").strip()
        vehicle_number_plate = request.POST.get("vehicle_number_plate", "").strip().upper()
        purpose = request.POST.get("purpose", "").strip()
        visit_to = request.POST.get("visit_to", "").strip()
        purpose_audio = request.FILES.get("purpose_audio")
        vehicle_image = request.FILES.get("vehicle_image")

        # --- Validation ---
        if not all([name, mobile_number, vehicle_number_plate, visit_to]) or (not purpose and not purpose_audio):
            messages.error(request, "Please fill all required fields (Purpose text or audio is required).")
            return render(request, "guest_register.html", {"admin_type": "security", "form_data": request.POST})
        
        if not re.fullmatch(r"\d{10}", mobile_number):
            messages.error(request, "Mobile number must be exactly 10 digits")
            return render(request, "guest_register.html", {"admin_type": "security", "form_data": request.POST})

        qr_text = f"GUEST-{uuid.uuid4()}"

        guest = GuestVehicle.objects.create(
            name=name, email=email, mobile_number=mobile_number,
            vehicle_number_plate=vehicle_number_plate, purpose=purpose,
            purpose_audio=purpose_audio, vehicle_image=vehicle_image,
            visit_to=visit_to, qr_text=qr_text, branch=branch,
            is_inside=True, entry_time=timezone.now()
        )

        staff_id = request.session.get("staff_id")
        staff = Staff.objects.filter(id=staff_id).first() if staff_id else None

        VehicleLog.objects.create(
            vehicle_number=vehicle_number_plate, scan_type='entry',
            vehicle_type='guest', notes=f"Guest entry for {name}, visiting {visit_to}", scanned_by=staff,
            branch=branch,
            audio_note=guest.purpose_audio
        )

        qr_image = qrcode.make(qr_text, box_size=4)
        buffer = BytesIO()
        qr_image.save(buffer, format="PNG")
        qr_image_base64 = base64.b64encode(buffer.getvalue()).decode('utf-8')

        context = {"admin_type": "security", "success": True, "guest": guest, "qr_image_base64": qr_image_base64}
        return render(request, "guest_register.html", context)

    return render(request, "guest_register.html", {"admin_type": "security"})

def vehicle_entry_exit_list(request):
    if request.session.get("admin_type") != "security":
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")

    # Filter Parameters
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')

    # Parse dates if provided
    parsed_start_date = None
    parsed_end_date = None
    if start_date_str:
        try:
            parsed_start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        except ValueError:
            parsed_start_date = None
    if end_date_str:
        try:
            parsed_end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except ValueError:
            parsed_end_date = None

    # Base query
    logs_qs = VehicleLog.objects.filter(branch__branch_id=branch_id, branch__organization__org_id=org_id)

    # Apply Date Filters
    if parsed_start_date and parsed_end_date:
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_end_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs_qs = logs_qs.filter(timestamp__range=(start_dt, end_dt))
    elif parsed_start_date:
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_start_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs_qs = logs_qs.filter(timestamp__range=(start_dt, end_dt))

    # Separate Entry and Exit logs
    entry_logs = logs_qs.filter(scan_type='entry').order_by('-timestamp')
    exit_logs = logs_qs.filter(scan_type='exit').order_by('-timestamp')

    # Calculate duration for exit logs
    for log in exit_logs:
        # Find the latest entry for this vehicle before this exit
        entry_log = VehicleLog.objects.filter(
            vehicle_number=log.vehicle_number,
            scan_type='entry',
            timestamp__lt=log.timestamp,
            branch=log.branch
        ).order_by('-timestamp').first()
        if entry_log:
            duration_seconds = (log.timestamp - entry_log.timestamp).total_seconds()
            duration_hours = duration_seconds / 3600
            # Check if late exit for commercial vehicles
            vehicle = Vehicle.objects.filter(vehicle_info__vehicle_number_plate=log.vehicle_number, purpose='Commercial', branch=log.branch).first()
            if vehicle and vehicle.exit_time:
                entry_date = entry_log.timestamp.date()
                if vehicle.entry_time <= vehicle.exit_time:
                    # Same day allowed exit
                    allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date, vehicle.exit_time))
                else:
                    # Next day allowed exit
                    allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date + timedelta(days=1), vehicle.exit_time))
                if log.timestamp > allowed_exit_dt:
                    log.is_late_exit = True  # Mark as late exit
                    log.notes = "Late Exit"
                else:
                    log.is_late_exit = False
            else:
                log.is_late_exit = False
            log.duration_hours = round(duration_hours, 2)
        else:
            log.duration_hours = None

    # For entry logs, calculate duration: if corresponding exit exists, to exit, else to now
    for log in entry_logs:
        exit_log = VehicleLog.objects.filter(
            vehicle_number=log.vehicle_number,
            scan_type='exit',
            timestamp__gt=log.timestamp,
            branch=log.branch
        ).order_by('timestamp').first()
        if exit_log:
            duration_seconds = (exit_log.timestamp - log.timestamp).total_seconds()
            duration_hours = duration_seconds / 3600
            log.duration_hours = round(duration_hours, 2)
            log.notes = "Duration to exit"
            # Check if the exit was late
            vehicle = Vehicle.objects.filter(vehicle_info__vehicle_number_plate=log.vehicle_number, purpose='Commercial').first()
            if vehicle and vehicle.exit_time:
                entry_date = log.timestamp.date()
                if vehicle.entry_time <= vehicle.exit_time:
                    allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date, vehicle.exit_time))
                else:
                    allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date + timedelta(days=1), vehicle.exit_time))
                if exit_log.timestamp > allowed_exit_dt + timedelta(minutes=30):
                    log.notes = "Duration to exit - Late Exit"
        else:
            duration_seconds = (timezone.now() - log.timestamp).total_seconds()
            duration_hours = duration_seconds / 3600
            log.duration_hours = round(duration_hours, 2)
            log.notes = "Duration to now"

    return render(request, "vehicle_entry_exit_list.html", {
        "entry_logs": entry_logs,
        "exit_logs": exit_logs,
        "admin_type": "security",
        "start_date": start_date_str,
        "end_date": end_date_str,
    })


def guest_entry_exit_list(request):
    if request.session.get("admin_type") != "security":
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")
    logs = []

    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")

    # Filter Parameters
    start_date_str = request.GET.get('start_date', '').strip()
    end_date_str = request.GET.get('end_date', '').strip()
    scan_type_filter = request.GET.get('scan_type', 'both')

    # Parse dates if provided
    parsed_start_date = None
    parsed_end_date = None
    if start_date_str:
        try:
            parsed_start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        except ValueError:
            parsed_start_date = None
    if end_date_str:
        try:
            parsed_end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except ValueError:
            parsed_end_date = None

    # Ensure end_date is not before start_date
    if parsed_start_date and parsed_end_date and parsed_end_date < parsed_start_date:
        parsed_end_date = parsed_start_date

    if branch_id:

        # Fetch logs for the security staff's branch, filtered for guests
        logs = VehicleLog.objects.filter(branch__branch_id=branch_id, branch__organization__org_id=org_id, vehicle_type='guest')

        # Apply Date Filters
        if parsed_start_date and parsed_end_date:
            start_dt = datetime.combine(parsed_start_date, datetime.min.time())
            end_dt = datetime.combine(parsed_end_date, datetime.max.time())
            if settings.USE_TZ:
                start_dt = timezone.make_aware(start_dt)
                end_dt = timezone.make_aware(end_dt)
            logs = logs.filter(timestamp__range=(start_dt, end_dt))
        elif parsed_start_date:
            start_dt = datetime.combine(parsed_start_date, datetime.min.time())
            end_dt = datetime.combine(parsed_start_date, datetime.max.time())
            if settings.USE_TZ:
                start_dt = timezone.make_aware(start_dt)
                end_dt = timezone.make_aware(end_dt)
            logs = logs.filter(timestamp__range=(start_dt, end_dt))

        # Apply Scan Type Filter
        if scan_type_filter in ['entry', 'exit']:
            logs = logs.filter(scan_type=scan_type_filter)

        logs = logs.order_by('-timestamp')

    return render(request, "guest_entry_exit_list.html", {
        "logs": logs,
        "admin_type": "security",
        "start_date": start_date_str,
        "end_date": end_date_str,
        "scan_type_filter": scan_type_filter,
    })

def transport_registered_entry_exit_list(request):
    if request.session.get("admin_type") != "transport":
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")

    # Filter Parameters
    start_date = request.GET.get('start_date', '').strip()
    end_date = request.GET.get('end_date', '').strip()
    scan_type_filter = request.GET.get('scan_type', 'both')

    # Parse dates if provided
    parsed_start_date = None
    parsed_end_date = None
    if start_date:
        try:
            parsed_start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_start_date = None
    if end_date:
        try:
            parsed_end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_end_date = None

    # Ensure end_date is not before start_date
    if parsed_start_date and parsed_end_date and parsed_end_date < parsed_start_date:
        parsed_end_date = parsed_start_date

    # Fetch logs for the branch, filtered for registered vehicles

    logs = VehicleLog.objects.filter(
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id,
        vehicle_type='registered'
    ).select_related('scanned_by').order_by('-timestamp')

    # RBAC: Transport staff can only see logs for vehicles they registered
    if admin_type == "transport":
        staff_id = request.session.get("staff_id")
        logs = logs.filter(vehicle__registered_by_id=staff_id)

    if parsed_start_date and parsed_end_date:
        logs = logs.filter(timestamp__date__range=[parsed_start_date, parsed_end_date])
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_end_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs = logs.filter(timestamp__range=(start_dt, end_dt))
    elif parsed_start_date:
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_start_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs = logs.filter(timestamp__range=(start_dt, end_dt))

    if scan_type_filter != 'both':
        logs = logs.filter(scan_type=scan_type_filter)

    # Calculate duration for exit logs
    for log in logs:
        if log.scan_type == 'exit':
            # Find the latest entry for this vehicle before this exit
            entry_log = VehicleLog.objects.filter(
                vehicle_number=log.vehicle_number,
                scan_type='entry',
                timestamp__lt=log.timestamp,
                branch=log.branch
            ).order_by('-timestamp').first()
            if entry_log:
                duration_seconds = (log.timestamp - entry_log.timestamp).total_seconds()
                duration_hours = duration_seconds / 3600
                # Check if late exit for commercial vehicles
                vehicle = Vehicle.objects.filter(vehicle_info__vehicle_number_plate=log.vehicle_number, purpose='Commercial').first()
                if vehicle and vehicle.exit_time:
                    entry_date = entry_log.timestamp.date()
                    if vehicle.entry_time <= vehicle.exit_time:
                        # Same day allowed exit
                        allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date, vehicle.exit_time))
                    else:
                        # Next day allowed exit
                        allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date + timedelta(days=1), vehicle.exit_time))
                    if log.timestamp > allowed_exit_dt:
                        log.is_late_exit = True
                        log.notes = "Late Exit"
                    else:
                        log.is_late_exit = False
                        log.notes = "On Time"
                else:
                    log.is_late_exit = False
                    log.notes = "On Time"
                log.duration_hours = round(duration_hours, 2)
            else:
                log.duration_hours = None
                log.notes = "No Entry Found"
        else:
            log.duration_hours = None
            log.is_late_exit = False

    return render(request, "transport_registered_entry_exit_list.html", {
        "logs": logs,
        "start_date": start_date,
        "end_date": end_date,
        "scan_type_filter": scan_type_filter,
        "admin_type": "transport"
    })

def transport_guest_entry_exit_list(request):
    if request.session.get("admin_type") != "transport":
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")

    # Filter Parameters
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    scan_type_filter = request.GET.get('scan_type', 'both')

    # Parse dates if provided
    parsed_start_date = None
    parsed_end_date = None
    if start_date:
        try:
            parsed_start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_start_date = None
    if end_date:
        try:
            parsed_end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_end_date = None

    # Fetch logs for the branch, filtered for guest vehicles
    logs = VehicleLog.objects.filter(
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id,
        vehicle_type='guest'
    ).select_related('scanned_by').order_by('-timestamp')

    # RBAC: Transport staff do not create guest vehicles, so they should not see guest logs
    if admin_type == "transport":
        logs = logs.none()

    if parsed_start_date and parsed_end_date:
        logs = logs.filter(timestamp__date__range=[parsed_start_date, parsed_end_date])
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_end_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs = logs.filter(timestamp__range=(start_dt, end_dt))
    elif parsed_start_date:
        logs = logs.filter(timestamp__date=parsed_start_date)
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_start_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs = logs.filter(timestamp__range=(start_dt, end_dt))

    if scan_type_filter != 'both':
        logs = logs.filter(scan_type=scan_type_filter)

    # Calculate duration for exit logs
    for log in logs:
        if log.scan_type == 'exit':
            # Find the guest vehicle for this log
            guest = GuestVehicle.objects.filter(vehicle_number_plate=log.vehicle_number, branch=log.branch).first()
            if guest and guest.entry_time and guest.exit_time:
                duration_seconds = (guest.exit_time - guest.entry_time).total_seconds()
                duration_hours = duration_seconds / 3600
                log.duration_hours = round(duration_hours, 2)
            else:
                log.duration_hours = None
        else:
            log.duration_hours = None

    # For guest logs, ensure audio_note is set from the guest's purpose_audio
    for log in logs:
        if log.vehicle_type == 'guest':
            guest = GuestVehicle.objects.filter(vehicle_number_plate=log.vehicle_number, branch=log.branch).first()
            if guest and guest.purpose_audio:
                log.audio_note = guest.purpose_audio

    return render(request, "transport_guest_entry_exit_list.html", {
        "logs": logs,
        "start_date": start_date,
        "end_date": end_date,
        "scan_type_filter": scan_type_filter,
        "admin_type": "transport"
    })

# Global variables for scanner cooldown and feedback
last_scan_data = None
last_scan_time = 0
last_feedback_text = ""
last_feedback_color = (0, 255, 0)
last_feedback_time = 0

def generate_frames(scan_type, branch_id, session_key, staff_id, org_id):
    global last_scan_data, last_scan_time, last_feedback_text, last_feedback_color, last_feedback_time

    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW) # Use CAP_DSHOW for better compatibility on Windows
    detector = cv2.QRCodeDetector()

    staff = None
    if staff_id:
        staff = Staff.objects.filter(id=staff_id).first()

    if not cap.isOpened():
        # Return a black image with error text
        error_img = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.putText(error_img, "Camera not found.", (50, 240), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
        _, jpeg = cv2.imencode('.jpg', error_img)
        frame_bytes = jpeg.tobytes()
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n\r\n')
        return

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        data, bbox, _ = detector.detectAndDecode(frame)
        current_time = time.time()

        if data and (current_time - last_scan_time > 3.0):
            last_scan_data = data
            last_scan_time = current_time

            try:
                if staff and staff.branch:
                    branch = staff.branch
                else:
                    branch = Branch.objects.get(branch_id=branch_id, organization__org_id=org_id)

                # 1. Check Registered Vehicle
                vehicle = Vehicle.objects.select_related('vehicle_info').filter(qr_text=data, branch=branch).first()

                if vehicle:
                    vehicle_number = vehicle.vehicle_info.vehicle_number_plate
                    if scan_type == 'entry':
                        if vehicle.is_inside:
                            last_feedback_text = f"DUPLICATE ENTRY: {vehicle_number}"
                            last_feedback_color = (0, 165, 255) # Orange
                            cache.set(f'scan_event_{session_key}', 'FAILURE', timeout=5)
                        else:
                            vehicle.is_inside = True
                            vehicle.save()
                            VehicleLog.objects.create(vehicle_number=vehicle_number, scan_type='entry', vehicle_type='registered', branch=branch, scanned_by=staff)
                            last_feedback_text = f"ENTRY: {vehicle_number}"
                            last_feedback_color = (0, 255, 0) # Green
                            cache.set(f'scan_event_{session_key}', 'SUCCESS', timeout=5)
                    else:
                        if not vehicle.is_inside:
                            last_feedback_text = f"DUPLICATE EXIT: {vehicle_number}"
                            last_feedback_color = (0, 165, 255) # Orange
                            cache.set(f'scan_event_{session_key}', 'FAILURE', timeout=5)
                        else:
                            vehicle.is_inside = False
                            vehicle.save()
                            VehicleLog.objects.create(vehicle_number=vehicle_number, scan_type='exit', vehicle_type='registered', branch=branch, scanned_by=staff)
                            last_feedback_text = f"EXIT: {vehicle_number}"
                            last_feedback_color = (0, 0, 255) # Red
                            cache.set(f'scan_event_{session_key}', 'SUCCESS', timeout=5)

                # 2. Check Guest Vehicle
                else:
                    guest = GuestVehicle.objects.filter(qr_text=data, branch=branch).first()
                    if guest:
                        if scan_type == 'entry':
                            if guest.is_inside:
                                last_feedback_text = f"DUPLICATE ENTRY: {guest.vehicle_number_plate}"
                                last_feedback_color = (0, 165, 255)
                                cache.set(f'scan_event_{session_key}', 'FAILURE', timeout=5)
                            else:
                                guest.is_inside = True
                                guest.save()
                                VehicleLog.objects.create(vehicle_number=guest.vehicle_number_plate, scan_type='entry', vehicle_type='guest', branch=branch, scanned_by=staff, audio_note=guest.purpose_audio)
                                last_feedback_text = f"GUEST ENTRY: {guest.vehicle_number_plate}"
                                last_feedback_color = (0, 255, 0)
                                cache.set(f'scan_event_{session_key}', 'SUCCESS', timeout=5)
                        else:
                            if not guest.is_inside:
                                last_feedback_text = f"DUPLICATE EXIT: {guest.vehicle_number_plate}"
                                last_feedback_color = (0, 165, 255)
                                cache.set(f'scan_event_{session_key}', 'FAILURE', timeout=5)
                            else:
                                guest.is_inside = False
                                guest.exit_time = timezone.now()
                                guest.save()
                                VehicleLog.objects.create(vehicle_number=guest.vehicle_number_plate, scan_type='exit', vehicle_type='guest', branch=branch, scanned_by=staff, audio_note=guest.purpose_audio)
                                last_feedback_text = f"GUEST EXIT: {guest.vehicle_number_plate}"
                                last_feedback_color = (0, 0, 255)
                                cache.set(f'scan_event_{session_key}', 'SUCCESS', timeout=5)
                    else:
                        last_feedback_text = "UNREGISTERED QR"
                        last_feedback_color = (0, 165, 255) # Orange
                        cache.set(f'scan_event_{session_key}', 'FAILURE', timeout=5)

                last_feedback_time = current_time

            except Exception as e:
                print(f"Scan Error: {e}")
                last_feedback_text = "DB ERROR"
                last_feedback_color = (0, 0, 255)
                last_feedback_time = current_time

        # Draw Feedback Text (persist for 3 seconds)
        if current_time - last_feedback_time < 3:
            # Add background for text readability
            (w, h), _ = cv2.getTextSize(last_feedback_text, cv2.FONT_HERSHEY_SIMPLEX, 1, 2)
            cv2.rectangle(frame, (10, 10), (10 + w, 50 + 10), (0, 0, 0), -1)
            cv2.putText(frame, last_feedback_text, (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, last_feedback_color, 2)

        _, jpeg = cv2.imencode('.jpg', frame)
        frame_bytes = jpeg.tobytes()
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n\r\n')

    cap.release()

def video_feed(request):
    scan_type = request.GET.get('type', 'entry')
    branch_id = request.session.get('branch_id')
    org_id = request.session.get('org_id')
    staff_id = request.session.get('staff_id')
    if not request.session.session_key:
        request.session.save()
    session_key = request.session.session_key
    return StreamingHttpResponse(generate_frames(scan_type, branch_id, session_key, staff_id, org_id), content_type='multipart/x-mixed-replace; boundary=frame')

def transport_reports(request):
    if request.session.get("admin_type") != "transport":
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")

    # Filter params
    start_date = request.GET.get('start_date', '').strip()
    end_date = request.GET.get('end_date', '').strip()

    # Parse dates if provided
    parsed_start_date = None
    parsed_end_date = None
    if start_date:
        try:
            parsed_start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_start_date = None
    if end_date:
        try:
            parsed_end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_end_date = None

    # Ensure end_date is not before start_date
    if parsed_start_date and parsed_end_date and parsed_end_date < parsed_start_date:
        parsed_end_date = parsed_start_date

    # Base query: Reported vehicles (notes/audio present, vehicle_type null)

    reports = VehicleLog.objects.filter(
        branch__branch_id=branch_id,
        branch__organization__org_id=org_id
    ).filter(
        Q(notes__isnull=False) & ~Q(notes='') | Q(audio_note__isnull=False)
    )

    # Apply Date Filters
    if parsed_start_date and parsed_end_date:
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_end_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        reports = reports.filter(timestamp__range=(start_dt, end_dt))
    elif parsed_start_date:
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_start_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        reports = reports.filter(timestamp__range=(start_dt, end_dt))

    reports = reports.order_by('-timestamp')

    return render(request, "transport_reports.html", {
        "reports": reports,
        "start_date": start_date,
        "end_date": end_date,
        "admin_type": "transport"
    })

def transport_late_reports(request):
    if request.session.get("admin_type") not in ["transport", "branch"]:
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")

    # Filter Parameters
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    # Parse dates if provided
    parsed_start_date = None
    parsed_end_date = None
    if start_date:
        try:
            parsed_start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_start_date = None
    if end_date:
        try:
            parsed_end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_end_date = None

    # Fetch logs for the branch
    logs = VehicleLog.objects.filter(branch__branch_id=branch_id, branch__organization__org_id=org_id, vehicle_type='registered').select_related('scanned_by')

    if parsed_start_date and parsed_end_date:
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_end_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs = logs.filter(timestamp__range=(start_dt, end_dt))
    elif parsed_start_date:
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_start_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs = logs.filter(timestamp__range=(start_dt, end_dt))

    # Fetch commercial vehicles for this branch
    commercial_vehicles = Vehicle.objects.filter(branch__branch_id=branch_id, branch__organization__org_id=org_id, purpose='Commercial').select_related('vehicle_info')
    veh_map = {v.vehicle_info.vehicle_number_plate: v for v in commercial_vehicles if v.vehicle_info}

    late_logs = []

    for log in logs:
        vehicle = veh_map.get(log.vehicle_number)
        if vehicle:
            # Add driver info
            if vehicle.driver:
                log.driver_name = vehicle.driver.driver_name
                log.driver_phone = vehicle.driver.mobile_number

            # Convert log timestamp to local time for comparison
            log_local = timezone.localtime(log.timestamp)
            log_time = log_local.time()

            if log.scan_type == 'entry' and vehicle.entry_time:
                if log_time > vehicle.entry_time:
                    log.allowed_time = vehicle.entry_time
                    late_logs.append(log)
            elif log.scan_type == 'exit' and vehicle.exit_time:
                # Find the corresponding entry log to determine the entry date
                entry_log = VehicleLog.objects.filter(
                    vehicle_number=log.vehicle_number,
                    scan_type='entry',
                    timestamp__lt=log.timestamp,
                    branch=log.branch
                ).order_by('-timestamp').first()

                if entry_log:
                    entry_date = timezone.localtime(entry_log.timestamp).date()
                    if vehicle.entry_time <= vehicle.exit_time:
                        # Same day allowed exit
                        allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date, vehicle.exit_time))
                    else:
                        # Next day allowed exit
                        allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date + timedelta(days=1), vehicle.exit_time))
                    
                    # Exact time check
                    if log.timestamp > allowed_exit_dt:
                        log.allowed_time = vehicle.exit_time
                        late_logs.append(log)
                else:
                    # Fallback: compare time only if no entry log found
                    if log_time > vehicle.exit_time:
                        log.allowed_time = vehicle.exit_time
                        late_logs.append(log)

    return render(request, "transport_late_reports.html", {"late_logs": late_logs, "start_date": start_date, "end_date": end_date, "admin_type": "transport"})

def check_scan_event(request):
    """
    Checks the cache for a recent scan event and returns it.
    The event is cleared after being read to prevent duplicate sounds.
    """
    event = cache.get(f'scan_event_{request.session.session_key}')
    if event:
        cache.delete(f'scan_event_{request.session.session_key}')
        return JsonResponse({'event': event})
    return JsonResponse({'event': None})

def security_reports(request):
    if request.session.get("admin_type") != "security":
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    org_id = request.session.get("org_id")

    if not branch_id or not org_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")

    # Handle Audio Upload
    if request.method == "POST" and "audio_note" in request.FILES:
        log_id = request.POST.get("log_id")
        try:
            log_entry = VehicleLog.objects.get(id=log_id)
            if not log_entry.audio_note:
                log_entry.audio_note = request.FILES["audio_note"]
                log_entry.save()
                messages.success(request, "Voice note saved successfully.")
            else:
                messages.warning(request, "Voice note already exists and cannot be changed.")
        except VehicleLog.DoesNotExist:
            messages.error(request, "Log entry not found.")
        return redirect("security_reports")

    # Filter Parameters
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    # Parse dates if provided
    parsed_start_date = None
    parsed_end_date = None
    if start_date:
        try:
            parsed_start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_start_date = None
    if end_date:
        try:
            parsed_end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            parsed_end_date = None

    # Fetch logs for the branch
    logs = VehicleLog.objects.filter(branch__branch_id=branch_id, branch__organization__org_id=org_id, vehicle_type='registered')

    if parsed_start_date and parsed_end_date:
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_end_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs = logs.filter(timestamp__range=(start_dt, end_dt))
    elif parsed_start_date:
        start_dt = datetime.combine(parsed_start_date, datetime.min.time())
        end_dt = datetime.combine(parsed_start_date, datetime.max.time())
        if settings.USE_TZ:
            start_dt = timezone.make_aware(start_dt)
            end_dt = timezone.make_aware(end_dt)
        logs = logs.filter(timestamp__range=(start_dt, end_dt))

    # Fetch commercial vehicles for this branch
    commercial_vehicles = Vehicle.objects.filter(branch__branch_id=branch_id, branch__organization__org_id=org_id, purpose='Commercial').select_related('vehicle_info')

    # Map vehicle number to vehicle object for O(1) lookup
    veh_map = {v.vehicle_info.vehicle_number_plate: v for v in commercial_vehicles if v.vehicle_info}

    late_entries = []
    late_exits = []

    for log in logs:
        vehicle = veh_map.get(log.vehicle_number)
        if vehicle:
            # Convert log timestamp to local time for comparison
            log_time = timezone.localtime(log.timestamp).time()

            if log.scan_type == 'entry' and vehicle.entry_time:
                if log_time > vehicle.entry_time:
                    log.allowed_time = vehicle.entry_time
                    late_entries.append(log)

            elif log.scan_type == 'exit' and vehicle.exit_time:
                # Find the corresponding entry log to determine the entry date
                entry_log = VehicleLog.objects.filter(
                    vehicle_number=log.vehicle_number,
                    scan_type='entry',
                    timestamp__lt=log.timestamp,
                    branch=log.branch
                ).order_by('-timestamp').first()

                if entry_log:
                    entry_date = timezone.localtime(entry_log.timestamp).date()
                    if vehicle.entry_time <= vehicle.exit_time:
                        allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date, vehicle.exit_time))
                    else:
                        allowed_exit_dt = timezone.make_aware(datetime.combine(entry_date + timedelta(days=1), vehicle.exit_time))
                    
                    if log.timestamp > allowed_exit_dt:
                        log.allowed_time = vehicle.exit_time
                        late_exits.append(log)

    return render(request, "security_reports.html", {
        "late_entries": late_entries,
        "late_exits": late_exits,
        "start_date": start_date,
        "end_date": end_date,
        "admin_type": "security"
    })

def mark_notification_as_read(request, notification_id):
    if request.session.get("admin_type") != 'transport':
        return JsonResponse({'status': 'error', 'message': 'Unauthorized'}, status=403)

    staff_id = request.session.get('staff_id')
    if not staff_id:
        return JsonResponse({'status': 'error', 'message': 'Authentication required'}, status=401)

    notification = get_object_or_404(Notification, id=notification_id, recipient_id=staff_id)
    notification.is_read = True
    notification.save()

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({'status': 'success'})
    else:
        return redirect(notification.link or 'transport_dashboard')

def mark_all_notifications_as_read(request):
    if request.session.get("admin_type") != 'transport':
        return JsonResponse({'status': 'error', 'message': 'Unauthorized'}, status=403)

    staff_id = request.session.get('staff_id')
    if not staff_id:
        return JsonResponse({'status': 'error', 'message': 'Authentication required'}, status=401)

    Notification.objects.filter(recipient_id=staff_id, is_read=False).update(is_read=True)

    return JsonResponse({'status': 'success', 'message': 'All notifications marked as read.'})
 