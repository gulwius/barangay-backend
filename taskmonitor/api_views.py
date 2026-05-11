from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import authenticate, get_user_model
from .models import Task, TaskSubmission, Equipment, BorrowingRecord
from .serializers import (
    TaskSerializer, TaskSubmissionSerializer, EquipmentSerializer,
    BorrowingRecordSerializer, AdminTaskSerializer, AdminUserSerializer,
)

User = get_user_model()

# PUBLIC
class PublicTaskListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        tasks = Task.objects.all().prefetch_related('assigned_to', 'submissions__submitted_by').order_by('-date_created')
        serializer = AdminTaskSerializer(tasks, many=True)
        return Response(serializer.data)

class PublicTaskDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, task_id):
        task = Task.objects.prefetch_related('assigned_to', 'submissions__submitted_by').get(id=task_id)
        serializer = AdminTaskSerializer(task)
        return Response(serializer.data)

class EquipmentListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        equipment = Equipment.objects.all()
        serializer = EquipmentSerializer(equipment, many=True)
        return Response(serializer.data)

# AUTH
class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = request.data.get('email')
        password = request.data.get('password')
        user = authenticate(request, username=email, password=password)
        if user:
            refresh = RefreshToken.for_user(user)
            return Response({
                'access': str(refresh.access_token),
                'refresh': str(refresh),
                'user': {
                    'id': user.id,
                    'email': user.email,
                    'first_name': user.first_name,
                    'last_name': user.last_name,
                    'is_staff': user.is_staff,
                    'is_superuser': user.is_superuser,
                    'id_number': user.id_number,
                    'phone_number': user.phone_number,
                    'date_joined': user.date_joined,
                }
            })
        return Response({'error': 'Invalid credentials'}, status=400)

# PERSONNEL
class MyTasksView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        tasks = request.user.assigned_tasks.all().prefetch_related('assigned_to', 'submissions__submitted_by')
        serializer = AdminTaskSerializer(tasks, many=True)
        return Response(serializer.data)

class MySubmissionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        submissions = TaskSubmission.objects.filter(submitted_by=request.user).order_by('-submitted_time')
        serializer = TaskSubmissionSerializer(submissions, many=True)
        return Response(serializer.data)

class SubmitProofView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        task = Task.objects.get(id=task_id)
        submission = TaskSubmission(
            task=task,
            submitted_by=request.user,
            latitude=request.data.get('latitude'),
            longitude=request.data.get('longitude'),
            image=request.FILES.get('image'),
        )
        submission.save()
        serializer = TaskSubmissionSerializer(submission)
        return Response(serializer.data)
    
class BorrowingListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        from .models import BorrowingRecord
        from .serializers import BorrowingRecordSerializer
        records = BorrowingRecord.objects.all().order_by('-borrowed_date')
        serializer = BorrowingRecordSerializer(records, many=True)
        return Response(serializer.data)
    
class ReportTaskView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        from .models import TaskReport
        from .serializers import TaskReportSerializer
        task = Task.objects.get(id=task_id)
        report = TaskReport.objects.create(
            task=task,
            reported_by=request.user,
            reason=request.data.get('reason'),
            details=request.data.get('details', ''),
        )
        serializer = TaskReportSerializer(report)
        return Response(serializer.data)


# ─── ADMIN ENDPOINTS ──────────────────────────────────────────────────────────

class AdminTaskListCreateView(APIView):
    """GET: public list with submissions. POST: admin creates task."""

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAuthenticated()]

    def get(self, request):
        tasks = Task.objects.all().prefetch_related('assigned_to', 'submissions__submitted_by')
        serializer = AdminTaskSerializer(tasks, many=True)
        return Response(serializer.data)

    def post(self, request):
        if not request.user.is_staff:
            return Response({'detail': 'Permission denied.'}, status=403)
        data = request.data
        task = Task(
            name=data.get('name', ''),
            description=data.get('description', ''),
            task_type=data.get('task_type', 'validation'),
            total_items=int(data.get('total_items', 1)),
            due_date=data.get('due_date') or None,
            location=data.get('location', ''),
            latitude=data.get('latitude') or None,
            longitude=data.get('longitude') or None,
        )
        task.save()
        assigned_to_ids = data.get('assigned_to', [])
        if assigned_to_ids:
            task.assigned_to.set(assigned_to_ids)
        serializer = AdminTaskSerializer(task)
        return Response(serializer.data, status=201)


class AdminTaskDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, task_id):
        if not request.user.is_staff:
            return Response({'detail': 'Permission denied.'}, status=403)
        try:
            task = Task.objects.get(id=task_id)
        except Task.DoesNotExist:
            return Response({'detail': 'Task not found.'}, status=404)
        task.delete()
        return Response(status=204)


class AdminTaskApproveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        if not request.user.is_staff:
            return Response({'detail': 'Permission denied.'}, status=403)
        try:
            task = Task.objects.get(id=task_id)
        except Task.DoesNotExist:
            return Response({'detail': 'Task not found.'}, status=404)

        if task.task_type == 'validation':
            task.submissions.filter(validation_status='pending').update(validation_status='approved')
            task.refresh_from_db()
            new_status = task.calculate_status()
        else:
            new_status = 'completed'

        Task.objects.filter(id=task_id).update(status=new_status)
        task.refresh_from_db()
        serializer = AdminTaskSerializer(task)
        return Response(serializer.data)


class AdminTaskRejectView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        if not request.user.is_staff:
            return Response({'detail': 'Permission denied.'}, status=403)
        try:
            task = Task.objects.get(id=task_id)
        except Task.DoesNotExist:
            return Response({'detail': 'Task not found.'}, status=404)

        reason = request.data.get('reason', '')
        task.submissions.filter(validation_status='pending').update(
            validation_status='rejected',
            rejection_reason=reason,
        )
        Task.objects.filter(id=task_id).update(status='failed')
        task.refresh_from_db()
        serializer = AdminTaskSerializer(task)
        return Response(serializer.data)


class AdminUserListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return Response({'detail': 'Permission denied.'}, status=403)
        users = User.objects.all().order_by('last_name', 'first_name')
        serializer = AdminUserSerializer(users, many=True)
        return Response(serializer.data)

    def post(self, request):
        if not request.user.is_staff:
            return Response({'detail': 'Permission denied.'}, status=403)
        data = request.data
        if User.objects.filter(email=data.get('email', '')).exists():
            return Response({'detail': 'A user with this email already exists.'}, status=400)
        user = User.objects.create_user(
            email=data['email'],
            password=data['password'],
            first_name=data.get('first_name', ''),
            last_name=data.get('last_name', ''),
            id_number=data.get('id_number', ''),
            phone_number=data.get('phone_number', ''),
        )
        serializer = AdminUserSerializer(user)
        return Response(serializer.data, status=201)


class AdminReportsListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return Response({'detail': 'Permission denied.'}, status=403)
        from .models import TaskReport
        from .serializers import TaskReportSerializer
        reports = TaskReport.objects.all().select_related('reported_by').order_by('-reported_at')
        serializer = TaskReportSerializer(reports, many=True)
        return Response(serializer.data)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        old_password = request.data.get('old_password', '')
        new_password = request.data.get('new_password', '')
        if not user.check_password(old_password):
            return Response({'detail': 'Current password is incorrect.'}, status=400)
        user.set_password(new_password)
        user.save()
        return Response({'detail': 'Password changed successfully.'})