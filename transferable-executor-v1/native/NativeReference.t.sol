// SPDX-License-Identifier: UNLICENSED
pragma solidity 0.8.33;

import {ReferenceImplementation} from "./Reference.t.sol";
import {NativeHandoff} from "./NativeHandoff.sol";

contract NativeReferenceTest is ReferenceImplementation, NativeHandoff {}
