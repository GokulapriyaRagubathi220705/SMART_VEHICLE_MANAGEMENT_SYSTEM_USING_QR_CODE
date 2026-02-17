from datetime import datetime
import re

from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, StreamingHttpResponse
from django.contrib import messages
from .models import Organization, Branch, Staff, Vehicle, VehicleLog, VehicleOwner, Driver, VehicleInfo, GuestVehicle
from django.db.models import Q
from django.utils import timezone
import qrcode
import uuid
import base64
from io import BytesIO
from django.core.files import File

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
            return redirect('org_admin_dashboard')

        # 2. Check Branch Admin
        # Model is Branch, field is branch_admin_name
        branch_admin = Branch.objects.filter(branch_admin_name=username).first()
        if branch_admin and branch_admin.password == password:
            request.session['admin_type'] = 'branch'
            request.session['branch_id'] = branch_admin.branch_id
            request.session['org_id'] = branch_admin.organization.org_id
            return redirect('branch_admin_dashboard')

        # 3. Check Transport Staff
        # Model is Staff, role is 'transport'
        transport_staff = Staff.objects.filter(name=username, role='transport').first()
        if transport_staff and transport_staff.password == password:
            request.session['admin_type'] = 'transport'
            request.session['staff_id'] = transport_staff.id
            request.session['branch_id'] = transport_staff.branch.branch_id
            return redirect('transport_dashboard')

        # 4. Check Security Staff
        # Model is Staff, role is 'security'
        security_staff = Staff.objects.filter(name=username, role='security').first()
        if security_staff and security_staff.password == password:
            request.session['admin_type'] = 'security'
            request.session['staff_id'] = security_staff.id
            request.session['branch_id'] = security_staff.branch.branch_id
            return redirect('security_dashboard')

        return render(request, 'admins_login.html', {'error': 'Invalid Username or Password'})

    return render(request, 'admins_login.html')
          

def admin_logout(request):
    request.session.flush()
    return redirect("admin_login")

# ------------------ DASHBOARDS ------------------
def super_admin_dashboard(request):
    if request.session.get("admin_type") != "super":
        return redirect("admin_login")

    # Filter Parameters
    
    # Parse dates if provided
    parsed_start_date = None
    if start_date_str:
           pass  # Or handle error

    parsed_end_date = None
    if end_date_str:
        try:
            parsed_end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except ValueError:
            pass  # Or handle error

    # Fetch system-wide statistics for the dashboard
    total_orgs = Organization.objects.filter(active=1).count()
    total_branches = Branch.objects.filter(active=1).count()
    total_staff = Staff.objects.filter(active=1).count()
    total_vehicles = Vehicle.objects.count()
    
    today = timezone.now().date()
    total_entries_today = VehicleLog.objects.filter(scan_type='entry', timestamp__date=today).count()
    total_exits_today = VehicleLog.objects.filter(scan_type='exit', timestamp__date=today).count()

    # Hierarchical Data Construction
    organizations = Organization.objects.filter(active=1).order_by('org_name')
    
    org_hierarchy = []
    
    for org in organizations:
        # Fetch active branches for this org
        branches = Branch.objects.filter(organization=org, active=1).order_by('branch_name')
        branch_list = []
        
        for branch in branches:
            # Fetch Staff
            staff_members = Staff.objects.filter(branch=branch, active=1).order_by('name')
            
            # Base Log Query
            logs_qs = VehicleLog.objects.filter(branch=branch)
            
            # Apply Filters
            if parsed_start_date and parsed_end_date:
                # Ensure end_date is not before start_date
                if parsed_end_date < parsed_start_date:
                    parsed_end_date = parsed_start_date
                logs_qs = logs_qs.filter(timestamp__date__range=[parsed_start_date, parsed_end_date])
            elif parsed_start_date:
              eparate Entry and Exit
            entry_logs = logs_qs.filter(scan_type='entry').order_by('-timestamp')
            exit_logs = logs_qs.filter(scan_type='exit').order_by('-timestamp')
            
            # Branch Stats
            v_count = Vehicle.objects.filter(branch=branch).count()
            
            branch_list.append({
                'obj': branch,
                'staff': staff_members,
                'entry_logs': entry_logs,
                'exit_logs': exit_logs,
                'vehicle_count': v_count,
                'staff_count': staff_members.count(),
                'log_count': logs_qs.count()
            })
            
        org_hierarchy.append({
            'obj': org,
            'branches': branch_list,
            'branch_count': branches.count()
        })

    return render(request, "super_admin_dashboard.html", {
        "admin_type": "super",
        "total_orgs": total_orgs,
        "total_branches": total_branches,
        "total_staff": total_staff,
        "total_vehicles": total_vehicles,
        "total_entries_today": total_entries_today,
        "total_exits_today": total_exits_today,
        "org_hierarchy": org_hierarchy,
        "start_date": start_date_str,
        "end_date": end_date_str,
        "scan_type_filter": scan_type_filter,
    })

def org_admin_dashboard(request):
    # ✅ Get org_id from session
    org_id = request.session.get("org_id")
    if not org_id:
        messages.error(request, "Organization ID not found. Please login again.")
        return redirect("admin_login")
        "org_id": org_id  # ✅ Pass to template
    })

def branch_admin_dashboard(request):
    # ✅ Get org_id and branch_id from session
    org_id = request.session.get("org_id")
    branch_id = request.session.get("branch_id")
    
    if not org_id or not branch_id:
        messages.error(request, "Session expired. Please login again.")
        return redirect("admin_login")
    
    return render(request, "branch_admin_dashboard.html", {
        "admin_type": "branch",
        "org_id": org_id,
        "branch_id": branch_id
    })

def transport_dashboard(request):
    return render(request, "transport_dashboard.html")

def security_dashboard(request):
    if request.session.get("admin_type") != "security":
        return redirect("admin_login")
        
    branch_id = request.session.get("branch_id")
    if not branch_id:
        messages.error(request, "Branch information not found in session.")
        return redirect("admin_login")

    try:
        branch = Branch.objects.get(branch_id=branch_id)
        today = timezone.now().date()

        # Count vehicles currently inside
        vehicles_inside_registered = Vehicle.objects.filter(branch=branch, is_inside=True).count()
        vehicles_inside_guest = GuestVehicle.objects.filter(branch=branch, is_inside=True).count()
        vehicles_inside = vehicles_inside_registered + vehicles_inside_guest

        # Count total entries and exits for today
        total_entries = VehicleLog.objects.filter(
            branch=branch, 
            timestamp__date=today, 
            scan_type='entry'
        ).count()
        
        total_exits = VehicleLog.objects.filter(
            branch=branch, 
            timestamp__date=today, 
            scan_type='exit'
        ).count()

        context = { "admin_type": "security", "vehicles_inside": vehicles_inside, "total_entries": total_entries, "total_exits": total_exits, }
    except Branch.DoesNotExist:
        messages.error(request, "Branch not found.")
        context = { "admin_type": "security", "vehicles_inside": "Error", "total_entries": "Error", "total_exits": "Error", }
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
        org.org_name = request.POST.get("org_name", "").strip()
        org.state = request.POST.get("state", "").strip()
        org.district = request.POST.get("district", "").strip()
        org.address_line1 = request.POST.get("address_line1", "").strip()
        org.address_line2 = request.POST.get("address_line2", "").strip()
        org.pincode = request.POST.get("pincode", "").strip()
        org.organisation_admin_name = request.POST.get("organisation_admin_name", "").strip()
        org.email = request.POST.get("email", "").strip()
        org.phone_number = request.POST.get("phone_number", "").strip()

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
        branches = Branch.objects.filter(branch_id=branch_id, active=1)
    else:
        # Organization admin can see all active branches
        branches = Branch.objects.filter(organization=org, active=1)

    form_data = request.POST if request.method == "POST" else {}

    if request.method == "POST":
        name = request.POST.get("staff_name", "").strip()
        role = request.POST.get("role")
        branch_id = request.POST.get("branch_id")
        email = request.POST.get("email", "").strip()
        phone = request.POST.get("phone_number", "").strip()
        password = request.POST.get("password", "").strip()

        # ---------------- VALIDATION ----------------
        if not name:
            messages.error(request, "Staff name is required")
        elif role not in ["security", "transport"]:
            messages.error(request, "Please select a role")
        elif not branch_id:
            messages.error(request, "Please select a branch")
        elif not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", email):
            messages.error(request, "Enter a valid email")
        elif not re.fullmatch(r"\d{10}", phone):
            messages.error(request, "Phone number must be 10 digits")
        elif not re.fullmatch(r"^(?=.*[A-Za-z])(?=.*\d)(?=.*[@$!%*?&]).{8}$", password):
            messages.error(request, "Password must be 8 chars with letter, number & special char")
        else:
            # Get branch object
            branch_obj = get_object_or_404(Branch, id=branch_id)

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
        staff.name = request.POST.get("staff_name", "").strip()
        staff.email = request.POST.get("email", "").strip()
        staff.phone_number = request.POST.get("phone_number", "").strip()
        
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
        staff.name = request.POST.get("staff_name", "").strip()
        staff.email = request.POST.get("email", "").strip()
        staff.phone_number = request.POST.get("phone_number", "").strip()
        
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

# ------------------ VEHICLE MANAGEMENT (TRANSPORT) ------------------

def add_owner(request):
    if request.session.get("admin_type") != "transport":
        return redirect("admin_login")
    if request.method == "POST":
        VehicleOwner.objects.create(
            owner_name=request.POST.get("owner_name"),
            mobile_number=request.POST.get("mobile_number"),
            address=request.POST.get("address"),
            email=request.POST.get("email"),
            owner_image=request.FILES.get("owner_image")
        )
        messages.success(request, "Vehicle Owner Added Successfully")
        return redirect("register_vehicle")
    return render(request, "add_owner.html", {"admin_type": "transport"})

def add_driver(request):
    if request.session.get("admin_type") != "transport":
        return redirect("admin_login")
    if request.method == "POST":
        Driver.objects.create(
            driver_name=request.POST.get("driver_name"),
            mobile_number=request.POST.get("mobile_number"),
            email=request.POST.get("email"),
            license_image=request.FILES.get("license_image"),
            driver_image=request.FILES.get("driver_image")
        )
        messages.success(request, "Driver Added Successfully")
        return redirect("register_vehicle")
    return render(request, "add_driver.html", {"admin_type": "transport"})

def add_vehicle_info(request):
    if request.session.get("admin_type") != "transport":
        return redirect("admin_login")
    if request.method == "POST":
        VehicleInfo.objects.create(
            vehicle_number_plate=request.POST.get("vehicle_number_plate"),
            vehicle_model=request.POST.get("vehicle_model"),
            vehicle_type=request.POST.get("vehicle_type"),
            vehicle_image=request.FILES.get("vehicle_image")
        )
        messages.success(request, "Vehicle Info Added Successfully")
        return redirect("register_vehicle")
    return render(request, "add_vehicle_info.html", {"admin_type": "transport"})

def register_vehicle(request):
    if request.session.get("admin_type") != "transport":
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
        staff_id = request.session.get("staff_id")
        
        branch = Branch.objects.filter(branch_id=branch_id).first()
        staff = Staff.objects.filter(id=staff_id).first()
        owner = VehicleOwner.objects.get(id=owner_id)
        driver = Driver.objects.get(id=driver_id)
        vehicle_info = VehicleInfo.objects.get(id=vehicle_info_id)
        
        if branch and staff:
            # Handle empty time strings
            if not entry_time:
                entry_time = None
            if not exit_time:
                exit_time = None

            # Generate QR Code
            qr = qrcode.make(qr_text)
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
                registered_by=staff
            )
            
            # Save QR image
            vehicle.qr_code_image.save(f'{qr_text}.png', File(blob), save=True)
            
            messages.success(request, "Vehicle Registered Successfully")
            return redirect("vehicle_list")
            
    # Fetch data for dropdowns
    owners = VehicleOwner.objects.all()
    drivers = Driver.objects.all()
    # Only show vehicle infos that are NOT yet registered
    registered_info_ids = Vehicle.objects.values_list('vehicle_info_id', flat=True)
    vehicle_infos = VehicleInfo.objects.exclude(id__in=registered_info_ids)
    
    return render(request, "register_vehicle.html", {
        "owners": owners,
        "drivers": drivers,
        "vehicle_infos": vehicle_infos,
        "admin_type": "transport"
    })

def update_vehicle(request, vehicle_id):
    if request.session.get("admin_type") != "transport":
        return redirect("admin_login")
    
    vehicle = get_object_or_404(Vehicle, id=vehicle_id)
    
    if request.method == "POST":
        # Update related objects
        if vehicle.vehicle_info:
            vehicle.vehicle_info.vehicle_number_plate = request.POST.get("vehicle_number")
            vehicle.vehicle_info.vehicle_type = request.POST.get("vehicle_type")
            vehicle.vehicle_info.save()
        
        if vehicle.owner:
            vehicle.owner.owner_name = request.POST.get("owner_name")
            vehicle.owner.mobile_number = request.POST.get("owner_phone")
            vehicle.owner.save()
            
        if vehicle.driver:
            vehicle.driver.driver_name = request.POST.get("driver_name")
            if "driving_license_img" in request.FILES:
                vehicle.driver.license_image = request.FILES["driving_license_img"]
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
        return redirect("vehicle_list")
        
    return render(request, "update_vehicle.html", {"vehicle": vehicle})

def vehicle_list(request):
    branch_id = request.session.get("branch_id")
    vehicles = Vehicle.objects.filter(branch__branch_id=branch_id)
    return render(request, "vehicle_list.html", {"vehicles": vehicles})

def scan_vehicle(request):
    if request.session.get("admin_type") != "security":
        return redirect("admin_login")

    # Get scan type (entry/exit) from URL parameter, default to 'entry'
    scan_type = request.GET.get("type", "entry")
    context = {"scan_type": scan_type, "admin_type": "security"}

    if request.method == "POST":
        if "scanned_data" in request.POST:
            scanned_data = request.POST.get("scanned_data", "").strip()
            if scanned_data:
                # Check if scanned data matches vehicle_number OR vehicle_qr_code
                # Updated for new model structure: check vehicle_info.vehicle_number_plate OR qr_text
                vehicle = Vehicle.objects.filter(
                    Q(vehicle_info__vehicle_number_plate__iexact=scanned_data) | 
                    Q(qr_text__iexact=scanned_data)
                ).first()
                
                if vehicle:
                    VehicleLog.objects.create(
                        vehicle_number=scanned_data,
                        scan_type=scan_type,
                        status="Allowed"
                    )
                    messages.success(request, f"✅ {scan_type.upper()} ALLOWED: {vehicle.vehicle_info.vehicle_number_plate} | Owner: {vehicle.owner.owner_name}")
                else:
                    # Log as Denied initially
                    VehicleLog.objects.create(
                        vehicle_number=scanned_data,
                        scan_type=scan_type,
                        status="Denied"
                    )
                    messages.error(request, f"❌ {scan_type.upper()} DENIED: Vehicle {scanned_data} not found.")
                    # Pass data to context to show report form
                    context["unregistered_vehicle"] = scanned_data
        
        elif "report_vehicle" in request.POST:
            vehicle_number = request.POST.get("vehicle_number")
            notes = request.POST.get("notes")
            audio_note = request.FILES.get("audio_note")
            
            VehicleLog.objects.create(
                vehicle_number=vehicle_number,
                scan_type=scan_type,
                status="Reported",
                notes=notes,
                audio_note=audio_note
            )
            messages.info(request, "⚠️ Vehicle Reported to Admin successfully.")
            
    return render(request, "scan_vehicle.html", context)

def guest_register(request):
    if request.session.get("admin_type") != "security":
        return redirect("admin_login")

    branch_id = request.session.get("branch_id")
    if not branch_id:
        messages.error(request, "Branch information not found in session.")
        return redirect("security_dashboard")

    try:
        branch = Branch.objects.get(branch_id=branch_id)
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

        # --- Validation ---
        if not all([name, mobile_number, vehicle_number_plate, purpose, visit_to]):
            messages.error(request, "Please fill all required fields.")
            return render(request, "guest_register.html", {"admin_type": "security", "form_data": request.POST})
        
        if not re.fullmatch(r"\d{10}", mobile_number):
            messages.error(request, "Mobile number must be exactly 10 digits")
            return render(request, "guest_register.html", {"admin_type": "security", "form_data": request.POST})

        qr_text = f"GUEST-{uuid.uuid4()}"

        guest = GuestVehicle.objects.create(
            name=name, email=email, mobile_number=mobile_number,
            vehicle_number_plate=vehicle_number_plate, purpose=purpose,
            visit_to=visit_to, qr_text=qr_text, branch=branch,
            is_inside=True, entry_time=timezone.now()
        )

        VehicleLog.objects.create(
            vehicle_number=vehicle_number_plate, scan_type='entry',
            vehicle_type='guest', notes=f"Guest entry for {name}, visiting {visit_to}",
            branch=branch
        )

        qr_image = qrcode.make(qr_text)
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
    logs = []
    if branch_id:
        # Fetch logs for the security staff's branch
        logs = VehicleLog.objects.filter(branch__branch_id=branch_id).order_by('-timestamp')
    
    return render(request, "vehicle_entry_exit_list.html", {"logs": logs, "admin_type": "security"})

def video_feed(request):
    """
    This view is a placeholder for the video stream.
    """
    return StreamingHttpResponse(lambda: (yield b''), content_type='image/jpeg')

def transport_reports(request):
    if request.session.get("admin_type") != "transport":
        return redirect("admin_login")
        
    reports = VehicleLog.objects.filter(status="Reported").order_by('-timestamp')
    return render(request, "transport_reports.html", {"reports": reports})
        messages.error(request, "Branch not found.")
        return redirect("security_dashboard")

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        mobile_number = request.POST.get("mobile_number", "").strip()
        vehicle_number_plate = request.POST.get("vehicle_number_plate", "").strip().upper()
        purpose = request.POST.get("purpose", "").strip()
        visit_to = request.POST.get("visit_to", "").strip()

        # --- Validation ---
        if not all([name, mobile_number, vehicle_number_plate, purpose, visit_to]):
            messages.error(request, "Please fill all required fields.")
            return render(request, "guest_register.html", {"admin_type": "security", "form_data": request.POST})
        
        if not re.fullmatch(r"\d{10}", mobile_number):
            messages.error(request, "Mobile number must be exactly 10 digits")
            return render(request, "guest_register.html", {"admin_type": "security", "form_data": request.POST})

        qr_text = f"GUEST-{uuid.uuid4()}"

        guest = GuestVehicle.objects.create(
            name=name, email=email, mobile_number=mobile_number,
            vehicle_number_plate=vehicle_number_plate, purpose=purpose,
            visit_to=visit_to, qr_text=qr_text, branch=branch,
            is_inside=True, entry_time=timezone.now()
        )

        VehicleLog.objects.create(
            vehicle_number=vehicle_number_plate, scan_type='entry',
            vehicle_type='guest', notes=f"Guest entry for {name}, visiting {visit_to}",
            branch=branch
        )

        qr_image = qrcode.make(qr_text)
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
    logs = []
    if branch_id:
        # Fetch logs for the security staff's branch
        logs = VehicleLog.objects.filter(branch__branch_id=branch_id).order_by('-timestamp')
    
    return render(request, "vehicle_entry_exit_list.html", {"logs": logs, "admin_type": "security"})

def video_feed(request):
    """
    This view is a placeholder for the video stream.
    """
    return StreamingHttpResponse(lambda: (yield b''), content_type='image/jpeg')

def transport_reports(request):
    if request.session.get("admin_type") != "transport":
        return redirect("admin_login")
        
    reports = VehicleLog.objects.filter(status="Reported").order_by('-timestamp')
    return render(request, "transport_reports.html", {"reports": reports})