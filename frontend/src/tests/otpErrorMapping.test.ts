import { describe, expect, it } from "vitest";
import { ApiError } from "../api/client";
import { otpErrorFromApiError } from "../pages/auth/OtpVerificationForm";

const t = (key: string) => key; // identity: assert on the resolved key, not copy

describe("otpErrorFromApiError", () => {
  it("does NOT map a 422 request-validation error to 'Invalid verification code'", () => {
    // This is the reported bug: an empty/short new_password returns 422, and
    // the old mapper turned it into a misleading "invalid code" message.
    const error = new ApiError(422, "new_password: String should have at least 8 characters");
    const result = otpErrorFromApiError(t, error);
    expect(result.reason).toBeUndefined();
    expect(result.message).toBe("new_password: String should have at least 8 characters");
    expect(result.message).not.toBe("otp.errorInvalid");
  });

  it("maps a genuine invalid-code 400 to the invalid reason", () => {
    const result = otpErrorFromApiError(t, new ApiError(400, "Invalid verification code"));
    expect(result.reason).toBe("invalid");
    expect(result.message).toBe("otp.errorInvalid");
  });

  it("maps an expired code detail to the expired reason", () => {
    const result = otpErrorFromApiError(t, new ApiError(400, "This verification code has expired. Request a new one."));
    expect(result.reason).toBe("expired");
    expect(result.message).toBe("otp.errorExpired");
  });

  it("maps a used-code detail to the used reason", () => {
    const result = otpErrorFromApiError(t, new ApiError(400, "This verification code has already been used. Request a new one."));
    expect(result.reason).toBe("used");
  });

  it("maps a too-many-attempts detail to the matching reason", () => {
    const result = otpErrorFromApiError(t, new ApiError(400, "Too many incorrect attempts. Request a new code."));
    expect(result.reason).toBe("too_many_attempts");
  });

  it("maps a limit-reached detail to the matching reason", () => {
    const result = otpErrorFromApiError(t, new ApiError(400, "Too many code requests. Please try again later."));
    expect(result.reason).toBe("limit_reached");
  });

  it("maps a cooldown detail to the matching reason", () => {
    const result = otpErrorFromApiError(t, new ApiError(400, "Please wait before requesting another code."));
    expect(result.reason).toBe("cooldown");
  });

  it("keeps the generic invalid message for an unrecognized 400", () => {
    const result = otpErrorFromApiError(t, new ApiError(400, "Some other failure"));
    expect(result.reason).toBeUndefined();
    expect(result.message).toBe("otp.errorInvalid");
  });
});
