from django.contrib import admin
from .models import Organization, Branch, Staff, Vehicle, VehicleLog, VehicleOwner, Driver, VehicleInfo, Notification

# Register your models here.
admin.site.register(Organization)
admin.site.register(Branch)
admin.site.register(Staff)
admin.site.register(Vehicle)
admin.site.register(VehicleOwner)
admin.site.register(Driver)
admin.site.register(VehicleInfo)
admin.site.register(VehicleLog)
admin.site.register(Notification)
