import type { Role } from "@/client"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

export const ROLES: Role[] = ["admin", "manager", "member"]

interface RoleSelectProps {
  value: Role | undefined
  onChange: (role: Role) => void
}

export const RoleSelect = ({ value, onChange }: RoleSelectProps) => (
  <Select value={value} onValueChange={(v) => onChange(v as Role)}>
    <SelectTrigger>
      <SelectValue placeholder="Select a role" />
    </SelectTrigger>
    <SelectContent>
      {ROLES.map((role) => (
        <SelectItem key={role} value={role} className="capitalize">
          {role}
        </SelectItem>
      ))}
    </SelectContent>
  </Select>
)
