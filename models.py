from django.db import models
from django.utils import timezone

# Create your models here.

class Organization(models.Model):
    org_id = models.CharField(max_length=50, unique=True)
    org_name = models.CharField(max_length=100)
    country = models.CharField(max_length=50, default="India")
    state = models.CharField(max_length=50)
    district = models.CharField(max_length=50)
    address_line1 = models.CharField(max_length=255)
    address_line2 = models.CharField(max_length=255, blank=True, null=True)
    pincode = models.CharField(max_length=10)
    organisation_admin_name = models.CharField(max_length=100)
    email = models.EmailField()
    phone_number = models.CharField(max_length=15)
    password = models.CharField(max_length=100)
    logo = models.ImageField(upload_to='org_logos/', blank=True, null=True)
    admin_type = models.IntegerField(default=2)
    created_by_type = models.IntegerField(default=1)
    active = models.IntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    modified_at = models.DateTimeField(auto_now=True)
    modified_by_type = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return self.org_name

class Branch(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='branches')
    branch_id = models.CharField(max_length=50)
    branch_name = models.CharField(max_length=100)
    branch_admin_name = models.CharField(max_length=100)
    email = models.EmailField()
    phone_number = models.CharField(max_length=15)
    password = models.CharField(max_length=100)
    profile_picture = models.ImageField(upload_to='branch_admins/', blank=True, null=True)
    address_line1 = models.CharField(max_length=255)
    address_line2 = models.CharField(max_length=255, blank=True, null=True)
    state = models.CharField(max_length=50)
    district = models.CharField(max_length=50)
    pincode = models.CharField(max_length=10)
    admin_type = models.IntegerField(default=3)
    created_by_type = models.IntegerField(default=2)
    active = models.IntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    modified_at = models.DateTimeField(auto_now=True)
    modified_by_type = models.IntegerField(null=True, blank=True)

    class Meta:
        unique_together = [['organization', 'branch_id']]

    def __str__(self):
        return self.branch_name

class Staff(models.Model):
    ROLE_CHOICES = [
        ('security', 'Security Staff'),
        ('transport', 'Transport Staff'),
    ]
    name = models.CharField(max_length=100)
    email = models.EmailField()
    phone_number = models.CharField(max_length=15)
    password = models.CharField(max_length=100)
    profile_picture = models.ImageField(upload_to='staff_photos/', blank=True, null=True)
    # Normalized: Removed 'organization' field as it is a transitive dependency.
    # Access organization via branch.organization
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='staff')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    created_by_type = models.IntegerField(default=2)
    created_by_id = models.CharField(max_length=50)
    active = models.IntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    modified_at = models.DateTimeField(auto_now=True)
    modified_by_type = models.IntegerField(null=True, blank=True)
    admin_type = models.IntegerField() # 4 for transport, 5 for security

    def __str__(self):
        return f"{self.name} ({self.role})"

class VehicleOwner(models.Model):
    owner_name = models.CharField(max_length=100)
    mobile_number = models.CharField(max_length=15)
    address = models.TextField()
    email = models.EmailField()
    owner_image = models.ImageField(upload_to='owners/', blank=True, null=True)
    owner_license_image = models.ImageField(upload_to='owner_licenses/', blank=True, null=True)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, null=True, blank=True)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, null=True, blank=True)
    created_by = models.ForeignKey(Staff, on_delete=models.CASCADE, null=True, blank=True)
    modified_by = models.ForeignKey(Staff, on_delete=models.SET_NULL, null=True, blank=True, related_name='modified_owners')
    created_by_type = models.IntegerField(default=4)  # 4 for transport, 3 for branch
    created_by_branch = models.CharField(max_length=100, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    active = models.IntegerField(default=1)
    modified_at = models.DateTimeField(auto_now=True)
    modified_by_type = models.IntegerField(null=True, blank=True)
    modifier_id = models.CharField(max_length=50, blank=True, null=True)

    def __str__(self):
        return self.owner_name

class Driver(models.Model):
    driver_name = models.CharField(max_length=100)
    mobile_number = models.CharField(max_length=15)
    email = models.EmailField()
    license_image = models.ImageField(upload_to='licenses/', blank=True, null=True)
    driver_image = models.ImageField(upload_to='drivers/', blank=True, null=True)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, null=True, blank=True)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, null=True, blank=True)
    created_by = models.ForeignKey(Staff, on_delete=models.CASCADE, null=True, blank=True)
    modified_by = models.ForeignKey(Staff, on_delete=models.SET_NULL, null=True, blank=True, related_name='modified_drivers')
    created_by_type = models.IntegerField(default=4)  # 4 for transport, 3 for branch
    created_by_branch = models.CharField(max_length=100, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    active = models.IntegerField(default=1)
    modified_at = models.DateTimeField(auto_now=True)
    modified_by_type = models.IntegerField(null=True, blank=True)
    modifier_id = models.CharField(max_length=50, blank=True, null=True)

    def __str__(self):
        return self.driver_name

class VehicleInfo(models.Model):
    VEHICLE_TYPES = [('Car', 'Car'), ('Bus', 'Bus'), ('Lorry', 'Lorry'), ('Auto', 'Auto'), ('Scooty', 'Scooty'), ('Bike', 'Bike'), ('Other', 'Other')]
    vehicle_number_plate = models.CharField(max_length=20)
    vehicle_model = models.CharField(max_length=100)
    vehicle_image = models.ImageField(upload_to='vehicles/', blank=True, null=True)
    vehicle_type = models.CharField(max_length=50, choices=VEHICLE_TYPES)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, null=True, blank=True)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, null=True, blank=True)
    created_by = models.ForeignKey(Staff, on_delete=models.CASCADE, null=True, blank=True)
    created_by_type = models.IntegerField(default=4)  # 4 for transport, 3 for branch
    created_by_branch = models.CharField(max_length=100, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    active = models.IntegerField(default=1)
    modified_at = models.DateTimeField(auto_now=True)
    modified_by_type = models.IntegerField(null=True, blank=True)
    modifier_id = models.CharField(max_length=50, blank=True, null=True)

    def __str__(self):
        return f"{self.vehicle_number_plate} ({self.vehicle_model})"

class Vehicle(models.Model):
    PURPOSE_CHOICES = [('Commercial', 'Commercial'), ('Personal', 'Personal')]
    # Fields made nullable to allow migration with existing data
    owner = models.ForeignKey(VehicleOwner, on_delete=models.CASCADE, null=True, blank=True)
    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, null=True, blank=True)
    vehicle_info = models.OneToOneField(VehicleInfo, on_delete=models.SET_NULL, null=True, blank=True)
    purpose = models.CharField(max_length=50, choices=PURPOSE_CHOICES, null=True, blank=True)
    qr_text = models.CharField(max_length=255, null=True, blank=True)
    route = models.TextField(blank=True, null=True)
    entry_time = models.TimeField(blank=True, null=True)
    exit_time = models.TimeField(blank=True, null=True)
    qr_code_image = models.ImageField(upload_to='qrcodes/', blank=True, null=True)
    is_inside = models.BooleanField(default=False, help_text="Is the vehicle currently inside the campus?")
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE)
    registered_by = models.ForeignKey(Staff, on_delete=models.SET_NULL, null=True, blank=True)
    modified_by = models.ForeignKey(Staff, on_delete=models.SET_NULL, null=True, blank=True, related_name='modified_vehicles')
    registered_by_type = models.IntegerField(default=4)  # 4 for transport, 3 for branch
    registered_by_branch = models.CharField(max_length=100, null=True, blank=True)
    active = models.IntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    modified_at = models.DateTimeField(auto_now=True)
    modified_by_type = models.IntegerField(null=True, blank=True)
    modifier_id = models.CharField(max_length=50, blank=True, null=True)

    def __str__(self):
        if self.vehicle_info:

            return self.vehicle_info.vehicle_number_plate
        return f"Vehicle {self.id} (Legacy)"

class GuestVehicle(models.Model):
    """
    Stores information about a temporary guest vehicle visit.
    """
    name = models.CharField(max_length=100, help_text="Name of the guest.")
    email = models.EmailField(help_text="Email address of the guest.")
    mobile_number = models.CharField(max_length=15, help_text="Guest's mobile number.")
    vehicle_number_plate = models.CharField(max_length=20, help_text="Vehicle's number plate.")
    purpose = models.TextField(help_text="The purpose of the visit.", blank=True, null=True)
    purpose_audio = models.FileField(upload_to='guest_audio/', blank=True, null=True, help_text="Audio recording of the purpose of visit.")
    vehicle_image = models.ImageField(upload_to='guest_vehicle_images/', blank=True, null=True, help_text="Image of the vehicle number plate.")
    visit_to = models.CharField(max_length=100, verbose_name="Person to Visit", help_text="The person or department the guest is visiting.")
    entry_time = models.DateTimeField(default=timezone.now, help_text="Timestamp when the guest vehicle entered.")
    exit_time = models.DateTimeField(null=True, blank=True, help_text="Timestamp when the guest vehicle exited.")
    is_inside = models.BooleanField(default=True, help_text="Is the guest vehicle currently inside the campus?")
    qr_text = models.CharField(max_length=255, unique=True, help_text="Unique text for temporary QR code generation.")
    branch = models.ForeignKey('Branch', on_delete=models.CASCADE, related_name="guest_vehicles")

    def __str__(self):
        return f"{self.name} - {self.vehicle_number_plate}"

    class Meta:
        verbose_name = "Guest Vehicle"
        verbose_name_plural = "Guest Vehicles"
        ordering = ['-entry_time']

class VehicleLog(models.Model):
    SCAN_TYPE_CHOICES = [('entry', 'Entry'), ('exit', 'Exit')]
    VEHICLE_TYPE_CHOICES = [('registered', 'Registered'), ('guest', 'Guest'), ('unregistered', 'Unregistered')]

    vehicle_number = models.CharField(max_length=20)
    scan_type = models.CharField(max_length=10, choices=SCAN_TYPE_CHOICES)
    timestamp = models.DateTimeField(auto_now_add=True)
    vehicle_type = models.CharField(max_length=20, choices=VEHICLE_TYPE_CHOICES, default='unregistered')
    notes = models.TextField(blank=True, null=True)

    branch = models.ForeignKey('Branch', on_delete=models.SET_NULL, related_name="vehicle_logs", null=True, blank=True)
    scanned_by = models.ForeignKey('Staff', on_delete=models.SET_NULL, null=True, blank=True)
    audio_note = models.FileField(upload_to='security_reports/audio_notes/', blank=True, null=True)

    def __str__(self):
        return f"{self.vehicle_number} ({self.vehicle_type}) - {self.scan_type}"

class Notification(models.Model):
    recipient = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name='notifications')
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    link = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"To {self.recipient.name}: {self.message}"
