import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { redirect, useNavigate } from "@tanstack/react-router"
import { AxiosError } from "axios"
import { toast } from "sonner"

import {
  type Body_login_login_access_token as AccessToken,
  LoginService,
  type Permission,
  type UserMePublic,
  type UserRegister,
  UsersService,
} from "@/client"
import { handleError } from "@/utils"
import useCustomToast from "./useCustomToast"

const isLoggedIn = () => {
  return localStorage.getItem("access_token") !== null
}

/**
 * Authorization on the client. The role -> permissions map lives only in the
 * backend (app/core/permissions.py); /users/me returns the current user's
 * effective `permissions`, and everything in the UI asks through here.
 * This is for UX only - the API enforces access.
 */
const hasPermission = (
  user: UserMePublic | null | undefined,
  permission: Permission,
) => !!user?.permissions.includes(permission)

/** Route guard for `beforeLoad`: reads the current user fresh from the API. */
const requirePermission = async (permission: Permission) => {
  let user: UserMePublic
  try {
    user = (await UsersService.readUserMe()).data
  } catch (error) {
    if (error instanceof AxiosError && error.response?.status === 401) {
      localStorage.removeItem("access_token")
      throw redirect({ to: "/login" })
    }
    throw error
  }
  if (!hasPermission(user, permission)) {
    toast.error("You don't have access to that page")
    throw redirect({ to: "/" })
  }
}

const useAuth = () => {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showErrorToast } = useCustomToast()

  const { data: user } = useQuery<UserMePublic | null, Error>({
    queryKey: ["currentUser"],
    queryFn: async () => (await UsersService.readUserMe()).data,
    enabled: isLoggedIn(),
  })

  const signUpMutation = useMutation({
    mutationFn: (data: UserRegister) =>
      UsersService.registerUser({ body: data }),
    onSuccess: () => {
      navigate({ to: "/login" })
    },
    onError: handleError.bind(showErrorToast),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] })
    },
  })

  const login = async (data: AccessToken) => {
    const response = await LoginService.loginAccessToken({
      body: data,
    })
    queryClient.clear() // never show a previous user's cached data
    localStorage.setItem("access_token", response.data.access_token)
  }

  const loginMutation = useMutation({
    mutationFn: login,
    onSuccess: () => {
      navigate({ to: "/" })
    },
    onError: handleError.bind(showErrorToast),
  })

  const logout = () => {
    localStorage.removeItem("access_token")
    // drop the previous user's cached data (including their permissions)
    queryClient.clear()
    navigate({ to: "/login" })
  }

  return {
    signUpMutation,
    loginMutation,
    logout,
    user,
  }
}

/** Component-level check: `const canWrite = useCan("users:write")`. */
const useCan = (permission: Permission) => {
  const { user } = useAuth()
  return hasPermission(user, permission)
}

export { hasPermission, isLoggedIn, requirePermission, useCan }
export default useAuth
