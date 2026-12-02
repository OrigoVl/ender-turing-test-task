// Note: the `PrivateService` is only available when generating the client
// for local environments
import {
  LoginService,
  PrivateService,
  type Role,
  UsersService,
  type UserUpdate,
} from "../../src/client"
import { client } from "../../src/client/client.gen"
import { firstSuperuser, firstSuperuserPassword } from "../config.ts"

client.setConfig({
  baseURL: `${process.env.VITE_API_URL}`,
})

export const createUser = async ({
  email,
  password,
}: {
  email: string
  password: string
}) => {
  const response = await PrivateService.createUser({
    body: {
      email,
      password,
      is_verified: true,
      full_name: "Test User",
    },
  })
  return response.data
}

// Role-aware helpers: PrivateService only creates members, so these go
// through the admin API as FIRST_SUPERUSER.
const adminHeaders = async () => {
  const { data } = await LoginService.loginAccessToken({
    body: { username: firstSuperuser, password: firstSuperuserPassword },
  })
  return { Authorization: `Bearer ${data.access_token}` }
}

export const createUserWithRole = async ({
  email,
  password,
  role,
}: {
  email: string
  password: string
  role: Role
}) => {
  const response = await UsersService.createUser({
    body: { email, password, role, full_name: "Test User", is_active: true },
    headers: await adminHeaders(),
  })
  return response.data
}

export const updateUser = async (userId: string, body: UserUpdate) =>
  UsersService.updateUser({
    path: { user_id: userId },
    body,
    headers: await adminHeaders(),
  })
