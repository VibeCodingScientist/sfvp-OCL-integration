// SPDX-License-Identifier: UNLICENSED
pragma solidity 0.8.33;

import {AuthorityVersion, ContractSignature} from "../contracts/ExecutorAuthority.sol";
import {HandoffSuite} from "./HandoffFixture.sol";

contract ReferenceAccount is AuthorityVersion, ContractSignature {
    uint256 private constant HALF = 0x7fffffffffffffffffffffffffffffff5d576e7357a4501ddfe92f46681b20a0;
    address public owner;
    uint64 public version = 1;

    constructor(address first) {
        owner = first;
    }

    receive() external payable {}

    function transferAuthority(address next) external {
        require(msg.sender == owner && next != address(0) && next != owner);
        owner = next;
        ++version;
    }

    function isValidSignature(bytes32 digest, bytes calldata signature) external view returns (bytes4) {
        if (signature.length != 65) return 0xffffffff;
        bytes32 r = bytes32(signature[:32]);
        bytes32 s = bytes32(signature[32:64]);
        uint8 v = uint8(signature[64]);
        if ((v == 27 || v == 28) && uint256(s) > 0 && uint256(s) <= HALF
            && ecrecover(digest, v, r, s) == owner) return 0x1626ba7e;
        return 0xffffffff;
    }
}

abstract contract ReferenceImplementation is HandoffSuite {
    ReferenceAccount private referenceAccount;

    function createAccount() internal override {
        referenceAccount = new ReferenceAccount(ownerA);
        account = referenceAccount;
        provider = referenceAccount;
    }

    function transferAuthority(address from, address to) internal override {
        vm.prank(from);
        referenceAccount.transferAuthority(to);
    }

    function accountDigest(bytes32 digest) internal pure override returns (bytes32) {
        return digest;
    }
}

contract ReferenceTest is ReferenceImplementation {}
