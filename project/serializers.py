from rest_framework import serializers
from decimal import Decimal, ROUND_HALF_UP
from catalog.models import Specialty, ProjectStatus, Subdivision, WorkCell
from catalog.serializers import SpecialtySerializer, SubdivisionSerializer, \
    ProjectStatusSerializer, WorkCellSerializer
from .models import Project


def round_coordinate(value):
    if value is None:
        return None
    return Decimal(value).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)

class ProjectSerializer(serializers.ModelSerializer):
    specialty = SpecialtySerializer()
    subdivision = SubdivisionSerializer()
    project_status = ProjectStatusSerializer()
    work_cell = WorkCellSerializer()
    shared_work_cells = WorkCellSerializer(many=True, read_only=True)

    # Campo de soft delete heredado de SoftDeletableModel
    is_removed = serializers.BooleanField(required=False)
   
    class Meta:
        model = Project
        fields = [
            'id',
            'name',
            'latitude',
            'work_cell',
            'shared_work_cells',
            'longitude',
            'specialty',
            'is_removed',
            'subdivision',
            'description',
            'project_status',
        ]

        read_only_fields = ['created', 'modified']


class ProjectWriteSerializer(serializers.ModelSerializer):
    specialty = serializers.PrimaryKeyRelatedField(queryset=Specialty.objects.all(), required=False, allow_null=True)
    subdivision = serializers.PrimaryKeyRelatedField(queryset=Subdivision.objects.all())
    project_status = serializers.PrimaryKeyRelatedField(queryset=ProjectStatus.objects.all())
    work_cell = serializers.PrimaryKeyRelatedField(queryset=WorkCell.objects.all())
    shared_work_cells = serializers.PrimaryKeyRelatedField(
        queryset=WorkCell.objects.all(), many=True, required=False
    )

    class Meta:
        model = Project
        fields = [
            'id',
            'name',
            'latitude',
            'work_cell',
            'shared_work_cells',
            'longitude',
            'specialty',
            'is_removed',
            'description',
            'subdivision',
            'project_status',
        ]
        extra_kwargs = {
            'name': {
                'required': True,
                'error_messages': {
                    'required': 'El nombre es obligatorio.',
                    'blank': 'El nombre no puede estar vacío.'
                }
            },
            'latitude': {
                'required': False,
                'error_messages': {
                    'invalid': 'Ingrese una latitud válida.'
                }
            },
            'longitude': {
                'required': False,
                'error_messages': {
                    'invalid': 'Ingrese una longitud válida.'
                }
            },
            'description': {
                'required': False,
                'allow_blank': True,
                'error_messages': {
                    'blank': 'La descripción no puede estar vacía.'
                }
            }
        }
        read_only_fields = ['created']

    def validate_latitude(self, value):
        if value is not None:
            value = round_coordinate(value)
            if value < -90 or value > 90:
                raise serializers.ValidationError("La latitud debe estar entre -90 y 90 grados.")
        return value

    def validate_longitude(self, value):
        if value is not None:
            value = round_coordinate(value)
            if value < -180 or value > 180:
                raise serializers.ValidationError("La longitud debe estar entre -180 y 180 grados.")
        return value

    def validate_description(self, value):
        if value and len(value.strip()) < 10:
            raise serializers.ValidationError("La descripción debe tener al menos 10 caracteres.")
        return value

    def validate(self, attrs):
        # La célula dueña no se repite como "adicional" (se ignora en silencio).
        if 'shared_work_cells' in attrs:
            owner = attrs.get('work_cell') or getattr(self.instance, 'work_cell', None)
            vistas, limpias = set(), []
            for cell in attrs['shared_work_cells']:
                if (owner is not None and cell.pk == owner.pk) or cell.pk in vistas:
                    continue
                vistas.add(cell.pk)
                limpias.append(cell)
            attrs['shared_work_cells'] = limpias
        return attrs

    def to_representation(self, instance):
        """Devuelve la representación con objetos anidados aunque sea un serializer de escritura"""
        ret = super().to_representation(instance)
        ret['specialty'] = SpecialtySerializer(instance.specialty).data if instance.specialty else None
        ret['subdivision'] = SubdivisionSerializer(instance.subdivision).data if instance.subdivision else None
        ret['project_status'] = ProjectStatusSerializer(instance.project_status).data if instance.project_status else None
        ret['work_cell'] = WorkCellSerializer(instance.work_cell).data if instance.work_cell else None
        ret['shared_work_cells'] = WorkCellSerializer(instance.shared_work_cells.all(), many=True).data

        return ret


class ProjectSimplifySerializer(serializers.ModelSerializer):
    specialty_name = serializers.CharField(source='specialty.name', read_only=True)
    subdivision_name = serializers.CharField(source='subdivision.name', read_only=True)
    project_status_name = serializers.CharField(source='project_status.name', read_only=True)
    work_cell_name = serializers.CharField(source='work_cell.name', read_only=True)
    udn_name = serializers.CharField(source='work_cell.udn.name', read_only=True)

    class Meta:
        model = Project
        fields = [
            'id', 'name', 'latitude', 'longitude', 'description',
            'specialty_name', 'subdivision_name', 'project_status_name',
            'work_cell_name', 'udn_name', 'is_removed'
        ]
